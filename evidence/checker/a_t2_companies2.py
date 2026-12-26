import duckdb,csv
c=duckdb.connect('cache/tmp/checka/t2.duckdb'); c.execute("set memory_limit='2GB'; set threads=4; set temp_directory='cache/duckdb'; set max_temp_directory_size='6GB'")
q=lambda s:c.execute(s).fetchall()
# my list of social networks, link shorteners, shared hosts, marketplaces (written by hand from the top-90 list + general knowledge)
mine="""instagram.com youtube.com youtu.be facebook.com fb.com fb.me m.me wa.me whatsapp.com twitter.com x.com linkedin.com pinterest.com threads.net t.me telegram.me google.com goo.gl g.co g.page share.google bit.ly linktr.ee tinyurl.com cutt.ly
blogspot.com blogspot.in business.site ueniweb.com wixsite.com wordpress.com weebly.com getmy.clinic webnode.page webnode.in jimdofree.com jimdosite.com site123.me godaddysites.com netlify.app vercel.app github.io web.app firebaseapp.com myshopify.com square.site carrd.co strikingly.com mystrikingly.com 000webhostapp.com tumblr.com dotpe.in ola.click zyrosite.com my.canva.site canva.site notion.site odoo.com company.site
indiamart.com justdial.com sulekha.com zomato.com swiggy.com tripadvisor.com tripadvisor.in magicpin.in booking.com agoda.com makemytrip.com goibibo.com airbnb.com airbnb.co.in practo.com lybrate.com urbanpro.com wikipedia.org wikidata.org amazon.in amazon.com flipkart.com tradeindia.com exportersindia.com yellowpages.in indiacom.com wedmegood.com weddingwire.in shaadisaga.com dineout.co.in eazydiner.com bookmyshow.com singleinterface.com gmail.com yahoo.com yahoo.co.in rediffmail.com hotmail.com quora.com reddit.com medium.com magicbricks.com 99acres.com housing.com nobroker.in oyorooms.com urbancompany.com cardekho.com carwale.com schools.org.in collegedunia.com shiksha.com vcard.link hotelsgds.com hihello.me nic.in gov.in bank.in""".split()
import pyarrow as pa
c.register('m',pa.table({'dom':sorted(set(mine))})); c.execute("create or replace table mylist as select dom from m")
c.execute("create or replace table autoportal as select dom from domstat where places>=5 and names>=5 and firsts*1.0/places>=0.35")
print("auto portal domains", q("select count(*),sum(places) from autoportal join domstat using(dom)"))
print("auto portals not in my hand list, biggest", q("select dom,places,names,firsts from autoportal join domstat using(dom) where dom not in (select dom from mylist) order by places desc limit 60"))
c.execute("create or replace table owndom as select dom from domstat where dom not in (select dom from mylist) and dom not in (select dom from autoportal)")
print("own registrable domains, strict", q("select count(*) from owndom"))
print("single-label strange / looks like file or typo TLD", q("select count(*) from owndom where length(split_part(dom,'.',1))<3"))
pc="'data/match/place_company.parquet'"
print("their own_domain that I call not own:", q(f"select own_domain,count(*) n from {pc} p where src='ov' and own_domain in (select dom from mylist union select dom from autoportal) group by 1 order by 2 desc limit 40"))
print("their own_domain not a registrable domain of mine (subdomain hosts)", q(f"select count(distinct own_domain) from {pc} where src='ov' and own_domain not in (select dom from domstat)"), q(f"select own_domain from (select distinct own_domain from {pc} where src='ov' and own_domain is not null and own_domain not in (select dom from domstat)) order by hash(own_domain) limit 25"))
print("their own, not in my set of own", q(f"select count(distinct own_domain) from {pc} where own_domain not in (select dom from owndom)"), "both", q(f"select count(distinct own_domain) from {pc} where own_domain in (select dom from owndom)"))
