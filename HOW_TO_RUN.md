# How to run it

Everything runs on this laptop, inside this one folder. No account, no key and no money is needed.

## The app

1. Open the folder `lead_engine` and double-click **`open_app.cmd`**.
2. The browser opens `http://127.0.0.1:8799`. Only this laptop can open that address.
3. Type what you want, then press **Start**. Before it starts, the app shows how it understood you, and you can change each part.

| Type this | You get |
|---|---|
| `dentists in Kochi` | Companies of that kind in that city, with website, phone and business email |
| `200 interior designers in Pune` | The same, up to 200 companies |
| `https://www.groww.in careers` | The company's live jobs, from the job board it uses |
| `https://unstop.com/hackathons` | The rows on that page |
| `grow companies in United Kingdom from https://btma.org/supplier-directory.php` | A company graph that finds more companies by itself |

The picture grows while it works. Each dot is a company:

| Colour | Meaning |
|---|---|
| Grey | Found in open data, website not confirmed |
| Light blue | The website answers and belongs to this company |
| Dark blue | A phone or business email was read there |
| Yellow | It also fits your request |

Click a row to see where every value came from and when. **Save as** gives Excel, CSV, JSON, text or Parquet, with the filters you set. **Leave out mobiles** removes mobile numbers, which in India often belong to one person.

Close the black window to stop the app. A run that already started carries on; press **Stop** in the app first if you want to end it.

## The commands

Open a terminal in the folder `lead_engine` and type `.\le` and the command. Files land in `exports\`.

| Demo | Command |
|---|---|
| 1. Kind and city to a list | `.\le find dentist Kochi --limit 100` |
| 2. Company to live jobs | `.\le jobs https://www.groww.in` |
| 3. One directory page to a growing graph | `.\le grow https://btma.org/supplier-directory.php --niche "engineering" --place "United Kingdom" --max-companies 300` |
| 4. A million rows matched | `.\le match` |
| 5. JavaScript site to a small adapter | `.\le adapt https://unstop.com/hackathons` |

Other commands: `.\le page <address>` reads the rows on any page, sheet, feed or PDF. `.\le load` carries on loading open place data. `.\le --help` lists everything.

**To stop a run:** press Ctrl+C once. **To carry on:** type the same command with `--run` and the run's name; it never asks a site twice for a page it already has.

## If something looks wrong

| You see | What to do |
|---|---|
| Many "we could not reach the site" | The Wi-Fi is weak. Sit nearer to the router, then run it again |
| "Nothing to visit" | That area is not loaded yet. Run `.\le load` for a while, or try another city |
| "A block page" or "refused" | The site said no. The engine never goes around that. Use another source |
| The app does not open | Close the old black window and double-click `open_app.cmd` again |

## Leave somebody out

Put their web address, email or phone number on its own line in `data\suppression.txt`. They are left out of every file from then on.
