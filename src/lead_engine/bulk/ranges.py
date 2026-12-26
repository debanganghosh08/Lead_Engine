"""Read chosen columns of a remote Parquet file through the polite fetcher: few, merged, paced range requests."""
import io

import pyarrow.parquet as pq


class SparseFile(io.RawIOBase):
    """A file of which only some byte ranges are present. Reading a hole is an error, never a silent zero."""

    def __init__(self, size):
        self.size, self.pos, self.parts = size, 0, []

    def add(self, start, data):
        self.parts.append((start, data))

    def readable(self):
        return True

    def seekable(self):
        return True

    def tell(self):
        return self.pos

    def seek(self, o, w=0):
        self.pos = o if w == 0 else self.pos + o if w == 1 else self.size + o
        return self.pos

    def read(self, n=-1):
        n = self.size - self.pos if n is None or n < 0 else min(n, self.size - self.pos)
        if n <= 0:
            return b""
        for a, d in self.parts:
            if a <= self.pos and self.pos + n <= a + len(d):
                o = self.pos - a
                self.pos += n
                return d[o:o + n]
        raise EOFError(f"byte range {self.pos}+{n} was not fetched")

    def readinto(self, b):
        d = self.read(len(b))
        b[:len(d)] = d
        return len(d)


async def get_range(fetcher, url, a, b, tries=4):
    """Bytes a..b (exclusive). Only a dropped connection is tried again; a refusal ends the load."""
    import asyncio
    last = ""
    for i in range(tries):
        r = await fetcher.get(url, kind="range", headers={"Range": f"bytes={a}-{b - 1}"}, max_body=b - a + 1)
        if r.ok and r.status == 206 and len(r.body) == b - a:
            return r.body, r
        last = f"{r.outcome} status={r.status} got={len(r.body)}/{b - a}"
        if r.outcome.startswith("refused") or r.outcome == "http_error":
            break
        await asyncio.sleep(3 * (i + 1))
    raise IOError(f"range {a}-{b} of {url}: {last}")


async def footer(fetcher, url, cache_path):
    """Parquet metadata, kept on disk so a release's footer is read once."""
    if cache_path.exists():
        raw = cache_path.read_bytes()
    else:
        tail, r = await get_tail(fetcher, url, 64 * 1024)
        size = int(r.headers["content-range"].rsplit("/", 1)[1])
        n = int.from_bytes(tail[-8:-4], "little") + 8
        meta = tail[-n:] if n <= len(tail) else (await get_range(fetcher, url, size - n, size - len(tail)))[0] + tail
        raw = size.to_bytes(8, "little") + meta
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = cache_path.with_suffix(".tmp")
        tmp.write_bytes(raw)
        tmp.replace(cache_path)
    size, meta = int.from_bytes(raw[:8], "little"), raw[8:]
    f = SparseFile(size)
    f.add(size - len(meta), meta)
    return pq.read_metadata(f), size


async def get_tail(fetcher, url, n):
    r = await fetcher.get(url, kind="range", headers={"Range": f"bytes=-{n}"}, max_body=n + 1)
    if not (r.ok and r.status == 206):
        raise IOError(f"tail of {url}: {r.outcome} {r.status}")
    return r.body, r


def column_ranges(md, group, wanted, join_gap):
    """Merged byte ranges for the wanted column paths of one row group."""
    rg, spans = md.row_group(group), []
    for c in range(rg.num_columns):
        col = rg.column(c)
        if col.path_in_schema in wanted:
            st = col.data_page_offset if col.dictionary_page_offset is None else min(col.dictionary_page_offset, col.data_page_offset)
            spans.append((st, st + col.total_compressed_size))
    spans.sort()
    out = [list(spans[0])]
    for a, b in spans[1:]:
        if a - out[-1][1] <= join_gap:
            out[-1][1] = max(b, out[-1][1])
        else:
            out.append([a, b])
    return out


async def read_group(fetcher, url, md, size, group, leaf_columns, join_gap=48 * 1024):
    f = SparseFile(size)
    for a, b in column_ranges(md, group, set(leaf_columns), join_gap):
        f.add(a, (await get_range(fetcher, url, a, b))[0])
    return pq.ParquetFile(f, metadata=md, pre_buffer=False).read_row_group(group, columns=list(leaf_columns), use_threads=False)
