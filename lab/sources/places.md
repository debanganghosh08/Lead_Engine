# Second source for places in India (scouted 26 Dec 2026)

Source 1 is Overture Maps places, India. The question here: which independent, commercially usable source can be matched against it on this laptop, on a slow line?

**Answer: AllThePlaces (CC0) for shops and branches, plus GLEIF (CC0) for registered companies.** No single second source that we could reach holds a million Indian rows. The million is the total of both sides, and almost all of it is Overture. That is stated wherever the number is used.

## What was tested

| Source | Licence | How it can be read | Rows for India | Verdict |
|---|---|---|---|---|
| **AllThePlaces**, run 2026-12-12-13-32-53 | CC0 waiver, stated on alltheplaces.xyz | One 3.59 GB zip. Its directory and single members can be read by range request, so only the Indian lists were taken | 108,344 announced in the run's own counts, **108,478 loaded** from 144 lists | **Used** |
| **GLEIF** legal entities | CC0, stated in GLEIF's LEI data terms (II.3) | The golden-copy CSV is one 519 MB zip member and cannot be sliced. The public API gives 200 rows a request | **422,642 loaded**, 418,610 of them active; 316,371 are used (active, no funds, no one-person firms) | **Used** for company names, addresses and registry numbers |
| **GeoNames** | not checked | robots.txt of `download.geonames.org` refuses our robot | none | **Rejected**: refused, not retried |
| **Foursquare OS Places** | Apache 2.0, stated in Foursquare's docs | The docs say the old public bucket was replaced by a catalogue that needs an account and an access token | none | **Rejected**: no logins or tokens. The file itself was never opened. About 5 % of Overture's Indian rows already come from Foursquare |
| **OpenStreetMap** | ODbL, share-alike | not tried | none | **Left out**: the licence would have to be kept apart from everything else |
| **MCA company master** (data.gov.in) | not checked | not tried | none | **Open**: worth a look with the owner's own free key |

## What the two sources are really like

- **AllThePlaces is chains only.** 73 % of the Indian rows come from five banks (HDFC 21,057, Bank of Baroda 19,229, Punjab National Bank 17,044, ICICI 16,702, Kotak 5,202). After them: Hindustan Petroleum 3,226, Domino's 2,750, IndusInd 2,693, Bata 1,789. It proves that places exist and where; it does not find new small companies.
- 94,700 of the 108,478 rows have a point, 60,463 a phone, 54,781 a website. HDFC cash machines have an address and no point, and one toll-free number sits on all 21,057 HDFC rows, so a phone number alone proves nothing there.
- Five Indian lists were empty in this run: Third Wave Coffee, Axis Bank, Sunglass Hut, Starbucks, Mio Amore.
- **It is not fully independent of Overture.** Overture already takes in AllThePlaces: every Overture row whose `datasets` contains `AllThePlaces` is left out before matching, or the source would be matched with itself. Both also go back to the chains' own store finders.
- **GLEIF has no phone, website or point.** It gives the exact legal name, the registered address and the company number (CIN or GSTIN). The registered office is often not the shop, so few rows can be matched for certain.
- **People are left out.** Almost one in four Indian GLEIF rows (97,110) is a one-person firm, whose registry number contains the owner's personal tax number. These numbers are not stored (`bulk/gleif.py`), and these rows are not matched.
- GLEIF's terms also say: do not suggest that GLEIF provides, supports or authorises our product.

## Run it again

```
$PY -I -X utf8 -m lead_engine.bulk.alltheplaces     # Indian lists of the newest run; goes on where it stopped
$PY -I -X utf8 -m lead_engine.bulk.gleif            # follows the API's own cursor; 1 request every 1.3 s
$PY -I -X utf8 lab/sources/make_places_samples.py   # the sample rows below
```

## 20 sample rows per source

Rejected sources have no sample rows because nothing was downloaded from them.

<!-- samples -->
### Overture Maps, India

| name | category | address | town | pin | phone | site | came_from |
|---|---|---|---|---|---|---|---|
| Plant Craft | nursery_and_gardening_store | 1st floor, SLV Nilaya, 24, 2nd Cross Rd | Bengaluru | 560048 | yes | plantcraft.In | Overture, meta |
| Kashi Ashram | religious_organization | Pandit Balmukand Bajpai Road | Lucknow | 226003 | - | - | Overture, meta |
| श्री शुक देव ऋषि जी शारटी ढघाँडू घाटीहाड़ | religious_organization | Sharti(Badunghi) | Mandi | 175124 | yes | youtube.com | Overture, meta |
| Laxmibai Nagar Wellness Centre | health_care | CGHS Wellness Centre, near NAVYUG SCHOOL | New Delhi | 110023 | yes | - | Overture, meta |
| Swaraj Realtors & Builders | real_estate_service | 17 Sai Krupa Society Road | Nagpur | 440015 | yes | - | Overture, meta |
| Bhavani Traders | shopping | Mumbai Main Road | Hyderabad | 500072 | - | dulux.in | Overture, meta |
| FlyGrate - Overseas Education & Travel Consultant | educational_service | 7-2-494, beside JayaRam hospital | Karimnagar | 505001 | - | - | Overture, meta |
| Shiv Shakti Dry Fruit and General Store | shopping | Road Number 2, Govandi West, Gavadi | Mumbai | 400043 | yes | - | Overture, meta |
| Colaba railway station | train_station | - | Mumbai | - | - | - | Overture, meta |
| Jogajog Tour & Travels | travel_service | DHARAMSHALA ROAD, near SBI | Madarihat | 735204 | yes | - | Overture, meta |
| Trishika Medical Store | pharmacy | SIMALUGURI, PRABHATIPUR, AS, India\n | Gohpur | 785686 | yes | - | Overture, meta |
| Modern Food Industries | restaurant | P 10, Taratala Road, New Alipore | Kolkata | 700053 | yes | - | Overture, meta |
| MM Builders | property_management | 81/E, Pem Mansion, North Main Road, Thanjai Salai, Vasan | Thiruvarur | 610001 | yes | - | Overture, meta |
| MKR Digital photography | event_photography_service | 4th Ln | Guntur | 522002 | yes | - | Overture, meta |
| Dev-Bhoomi uttarakhand | travel_service | JOGIWALA | Rishikesh Sub-District | 249201 | - | - | Overture, meta |
| Rentokil | pest_control_service | 1st Floor, Ambika Apartment | Kolkata | 700157 | yes | rentokil-pestcontrolindia.com | DAC, Overture |
| More Computers | shopping | Shop No.15,16,17 J T Mahajan Complex | Yawal | 425301 | yes | - | Overture, meta |
| Shyam Engineering Company | party_and_event_planning |  | Ondal | 713321 | yes | - | Overture, meta |
| Knotify wedding studio | event_photography_service | Sathiya nagar, Ammapet,salem | Salem | 636003 | yes | - | Overture, meta |
| Guru Kripa Girls Residence | hostel | B26, Guru Kripa Niwas, Govindpuri | Gwalior | 474011 | yes | - | Overture, meta |

### AllThePlaces, India (one row each from 20 of the 144 lists)

| name | branch | category | address | pin | phone | site | spider |
|---|---|---|---|---|---|---|---|
| Adidas | - | shop=sports | South Extension, Part 1 G-4, Delhi, Delhi, 110049 | 110049 | - | adidas.com | adidas |
| Bevco | Karuvelippady | shop=alcohol | Karuvelippady, R C Road, West Karuvelippady, Kochi. PIN-682005 | - | yes | - | bevco_in |
| Anytime Fitness | New Delhi, Connaught Place | leisure=fitness_centre | B 37 and 38, 1st Floor Connaught Place, New Delhi, Delhi, 110001 | 110001 | yes | anytimefitness.co.in | anytime_fitness |
| Tiffany & Company | New Delhi - The Chanakya | shop=jewelry | Ground Floor, Yashwant Place Commercial Complex, Chanakyapuri, Delhi, 110021 | 110021 | yes | tiffany.com | tiffany |
| Location Bank | India | office=company | G Block Rd, C, 20, G Block BKC, Mumbai, Maharashtra, 400051 | 400051 | yes | locationbank.co | location_bank_company |
| Baazar Kolkata | - | shop=clothes | Kumarpur, Kanthi, Baghmari, Contai, West Bengal 721401 | - | - | - | baazar_kolkata_in |
| United Harley-Davidson | - | shop=motorcycle | PLOT NO 655, UTTARDHAUNA, TIWARIGANJ, FAIZABAD ROAD, Lucknow, UP, 226028 | 226028 | yes | - | harley_davidson |
| Novotel New Delhi Aerocity | - | tourism=hotel | Asset No 2, Aerocity Hospitality District, IGI Airport New Delhi, 110037 NEW DELHI | - | yes | all.accor.com | accor |
| Hard Rock Hotel Goa | - | tourism=hotel | 370/14, Bishop Alex Dias Road, Porba Vaddo, Bardez, Calangute, 403516, India | 403516 | - | hardrockhotels.com | hard_rock |
| TAG Heuer | BOUTIQUE TAG HEUER MALL OF INDIA | shop=watches | Mall of India, Noida, 201301 | 201301 | yes | tagheuer.com | tag_heuer |
| Hotel O by OYO Chandigarh Road Formerly Royal Woods | - | tourism=hotel | Near Singhpura Chowk, Singhpura / 10 mins away from Ghaggar Railway Station / 15 mins away | - | - | oyorooms.com | oyo |
| Cromā | Madanapalle | shop=electronics | Sangam Hall, Door No.3/146-C-3-2, SY.No. 142-2, Kadiri Road, 3rd Ward of B.K. Palle - Reve | 517325 | - | croma.com | croma_in |
| F45 Training | Kondapur | leisure=fitness_centre | Kondapur, Hyderabad, Telangana, India | - | - | f45training.com | f45_training |
| Versace | New Delhi Emporio Mall | shop=clothes | DLF Emporio Mall - 141 Ground Floor, 4, Nelson Mandela Marg, Vasant Kunj, New Delhi, Delhi | 110070 | yes | versace.com | versace |
| Radisson Resort & Spa Khopoli | - | tourism=hotel | Survey No.25/1-4, Off Mumbai Pune Expressway, Sangadewadi, Khopoli, 410203 | 410203 | yes | radissonhotels.com | radisson_hotels |
| Burberry | Burberry | shop=clothes | 33 Syed Amir Ali Avenue, Kolkata, West Bengal, 700017 | 700017 | yes | - | burberry |
| OVS India Mumbai | - | shop=clothes | Lal Bahadur Shastri Marg, Amrut Nagar, Mumbai, Ghatkopar West, 400086 | 400086 | - | ovsfashion.com | ovs |
| Kotak Mahindra Bank | Annaram | amenity=bank | Kotak Mahindra Bank Ltd; 18-394/2/0/2, Mallikarjuna Colony, Shadnagar, Annaram - 509216. A | 509216 | - | - | kotak_mahindra_bank_in |
| Sephora | DLF Promenade Mall Delhi | shop=cosmetics | Store No. 184-187, Ground Floor, Dlf Promenade Mall Vasant Kunj, New Delhi-110070 | - | yes | sephora.in | sephora_in |
| Ashley Bengaluru, KA | - | shop=furniture | 11 Dickenson Rd, Bengaluru, KA, 560042 | 560042 | yes | stores.ashleyfurniture.com | ashley_furniture |

### GLEIF, India (funds and one-person firms left out)

| name | address | pin | category | status | registry_number | lei |
|---|---|---|---|---|---|---|
| SECPOD TECHNOLOGIES PRIVATE LIMITED | #12 Subramanya Arcade TOWER B Ground Floor, Bannerghatta Main Road,, Bangalore, 560029 | 560029 | GENERAL | ACTIVE | U72200KA2008PTC047494 | 894500OLN3L84K0PKM26 |
| JAGRAN VYAPAAR PVT LTD | 1 DEBIRPARA Chamrail, West Bengal, Howrah, 711114 | 711114 | GENERAL | ACTIVE | U51109WB1993PTC061127 | 6488S991WBZ0K75GI066 |
| J. K. CONSTRUCTION | 39K/8D/7P, KARELI, VIP COLONY GAUS NAGAR, Uttar Pradesh, Prayagraj, 211016 | 211016 | GENERAL | ACTIVE | 09AASFJ1707H1Z5 | 648800DPKKCSO518RZ24 |
| MTR ENGINEERING SERVICES | ROBERTSON BLOCK, 153, I MAIN, III CROSS, RAMACHANDRAPURAM, Bengaluru, 560021 | 560021 | GENERAL | ACTIVE | 29AAKFM5883F1ZR | 9845001BB7F078CC9833 |
| VAIBHU INFRA TECH INDIA PRIVATE LIMITED | D No. 8-3-977/7 & 8, FLAT NO. 303 PREMSAI APARTMENT, SRINAGAR COLONY, HYDERABAD, 500073 | 500073 | GENERAL | ACTIVE | U45200TG2010PTC066667 | 984500E3FADVBD4A4D41 |
| DOWN TOWN DINERS PRIVATE LIMITED | 383/2 Old DLF Industrial Area, Mehrauli Gurgaon Road, Near GNH Hospital, GURUGRAM, 122001 | 122001 | GENERAL | ACTIVE | U55101HR2010PTC064029 | 894500606ILO8LRF6390 |
| NARANG SCIENTIFIC WORKS PRIVATE LIMITED | GI-III, MAYAPURI INDUSTRIAL AREA, PHASE-II, DELHI, NEW DELHI, 110064 | 110064 | GENERAL | ACTIVE | U74899DL1979PTC009426 | 6488OC0M2690SV82AX17 |
| SUKH SEVA SANSTHAN | RUPAPUR BADEPURA BHANDSAR NAWABGANJ, UTTAR PRADESH, BAREILLY, 243122 | 243122 | GENERAL | ACTIVE | UP/2018/0196229 | 335800U7GEHU94YU3I60 |
| YASH ENGITECH PRIVATE LIMITED | B2 2374, Basant Kunj, Delhi, 110070 | 110070 | GENERAL | ACTIVE | U45309DL2021PTC379873 | 984500404ECD66BB1A96 |
| SHRI BALAJI SHIKSHAN PRASARAK MANDAL AMBAJOGAI | GURUWARPETH, AMBAJOGAI, BEED, 431517 | 431517 | GENERAL | ACTIVE | MH/2017/0169701 | 9845008085C981574549 |
| J D CREATION | GROUND FLOOR, SHOP NO4, Sachinam Heights Wing A, Motibai Road, Tardeo, Mumbai, 400007 | 400007 | GENERAL | ACTIVE | 27AAGFJ0987M1ZS | 894500PHZG3G0AVEK536 |
| PLATINUM TRUST NOV 2024 - TRANCHE II | 04TH FLOOR, MISTRY BHAVAN, 122 DINSHAW VACHHA ROAD, CHURCHGATE, MUMBAI -, MUMBAI, 400020 | 400020 | GENERAL | ACTIVE | - | 33580087MCMDB8UJG788 |
| ARTISAN NETCOM (INDIA) PRIVATE LIMITED | H-3/130 VIKAS PURI, Delhi, NEW DELHI, 110018 | 110018 | GENERAL | ACTIVE | U72300DL2013PTC258677 | 6488N93852SP7AGP8L21 |
| LAKSHMANARAJU CASHEWS | 36/12,13B,14,15,16, SRIRAMAVALASA, AMADALAVALASA, SRIKAKULAM, 532185 | 532185 | GENERAL | ACTIVE | 37AAHFL9733E1Z3 | 3358001P8VT96XSUOY53 |
| S M MOHAMED IBRAHIM AND SONS | 1ST FLOOR, NO.15/11, CRESENT APARTMENT, KHAJAMIAN STREET, KHAJANAGAR, TIRUCHIRAPPALLI, 620 | 620020 | GENERAL | ACTIVE | 33AAOFS1238G1Z9 | 335800JE5GP4I1Z79Y25 |
| Merit Polymers Private Limited | Survey No. 370/1(2), Kachigam, Daman, 396210 | 396210 | GENERAL | ACTIVE | U25209DD2021PTC009885 | 254900GSPRMVSEEGQF41 |
| VYOMA EXIM PRIVATE LIMITED | 106, SHREE RAM INDUSTRIAL ESTATE,, OLD NAGARDAS CROSS ROAD,, ANDHERI EAST MUMBAI, MUMBAI,  | 400069 | GENERAL | ACTIVE | U52190MH2009PTC195349 | 335800QKXC1425JWWZ37 |
| DRSTORE HEALTHCARE SERVICES INDIA PVT LTD | SHOP NO SA 44, 2ND FLOOR LAKE CITY MALL,, GHODBUNDER ROAD, KAPURBA, WDI,, THANE, THANE, 40 | 400607 | GENERAL | ACTIVE | U85100MH2015PTC267307 | 335800HUK4H9PNQZ8446 |
| ASTARC INFRASTRUCTURE PRIVATE LIMITED | ASTARC HOUSE, 76/79, MAKWANA LANE, TAKPADA, OFF. ANDHERI KURLA ROAD, MAROL, ANDHERI (E), M | 400059 | GENERAL | ACTIVE | U45203MH2007PTC176846 | 254900R0ID8DGIRK3703 |
| NEELKANTH PHARMA LOGISTICS PRIVATE LIMITED | Plot No. 153, First Floor Patparganj Industrial Area, Delhi, 110092 | 110092 | GENERAL | ACTIVE | U51909DL2022PTC394129 | 894500WMCHHA04O6FG45 |
