# Supported models

Only one purifier, the **OxyPure 47010**, has been tested on real hardware. Everything else on this page is an
estimate from NuWave's published manuals and product pages, checked against what the integration actually does.
If you own one of the other models, please [report it](https://github.com/m3636/NuWave-Home-Assistant-Integration/issues/new?template=new_model.yml)
so it can move up a tier.

## How the integration decides what it can talk to

Three facts about the code decide which models can work:

1. **Transport.** The integration speaks the Tuya local LAN protocol (v3.3, 3.4 or 3.5 on TCP 6668) through
   tinytuya. NuWave's *NuWave Connect* app is a white-label Tuya app, so any NuWave product paired with it has a
   Tuya Wi-Fi module and a local key. A product without Wi-Fi cannot be reached at all.
2. **Data points.** Every entity is built from one fixed table, [`dp_map.py`](../custom_components/nuwave/dp_map.py),
   read from a 47010 by toggle-and-diff. Tuya lets each product define its own DP ids, and NuWave uses custom ids
   (101 and up) for Turbo, Ultimate Clean, Sleep, Eco and the filter flags. A different product only works fully
   if its firmware uses the same ids and the same enum values.
3. **Discovery.** The *Discovered* card appears only for a device whose Tuya product key is the 47010's. A model
   with a different product key can still be added with manual or guided setup, but it will not be offered
   automatically.

## Fully supported

| Model | Name | Evidence |
| --- | --- | --- |
| 47010 | OxyPure Smart Air Purifier | Tested on a real unit: power, fan speeds 1-6, Auto, Eco, Sleep, Ultimate Clean, timer, Turbo, air quality, odor and push updates all work. |

## Likely supported, not yet verified

These are sold under the same name with manuals that describe the same control panel as the 47010: power, six fan
speeds, Auto, Ultimate Clean, Eco, Sleep, Turbo (½/1/2 h), timer (½/1/2/4/8/12 h), Air and Odor bars, Clean
Filter 2 and Replace Filter 4, and Wi-Fi on 2.4 or 5 GHz. NuWave lists all four on the same product page, which
points to retailer or bundle variants of one product. That would usually mean the same Tuya firmware, but nobody
has confirmed it.

| Model | Name | What could differ |
| --- | --- | --- |
| 47011 | OxyPure Smart Air Purifier | Probably nothing. If the product key differs, it will not appear under *Discovered*. |
| 47012 | OxyPure Smart Air Purifier | As above. |
| 47013 | OxyPure Smart Air Purifier | As above. Its manual does not name the Wi-Fi bands. |

## Partially supported (expected)

These are Wi-Fi purifiers controlled by NuWave Connect, and their manuals describe the same family of modes (Auto,
Ultimate Clean, Eco, Sleep, Turbo, six fan speeds, PM2.5 and odor sensors). That makes it likely they reuse much of
the same DP layout, so power and fan speed will probably work. They are newer or older designs with different
panels, though, so some entities may show the wrong value or nothing, and their extra features are not exposed.
Treat these as untested.

| Model | Name | Known differences from the 47010 |
| --- | --- | --- |
| 47001 (47001-47009) | OxyPure Smart Air Purifier, first generation | 2.4 GHz only, an earlier design. The timer and filter layout match, but its firmware is older and may use a different protocol version or DP layout. |
| 47251, 47261, 47262 | OxyPure Zero / Zero E1000 | Adds Air Flow Angle (30°/60°/90°) and Mute, which have no entity. Eco starts from Auto instead of Power + Ultimate Clean. Filter indicators are Clean Filter 2 and 4. |
| 47351, 47361 | OxyPure Zero E500 | 2.4 GHz only. Filters are 2 (clean) and 3 (replace), not 2 and 4. |
| 47602 | OxyPure Zero Plus | One combined Clean Filter 2/3 indicator and no replace-filter light. |
| 47901 | Nuwave Forever | Adds Air Flow Angle and Mute. Both filter indicators are clean-only (washable filters). |
| 47607 | Nuwave Forever Plus | One combined Clean Filter 2/3 indicator. |

## Not supported

| Product | Reason |
| --- | --- |
| OxyPure HEPA (47501, 47502, "HEPA 105") | No Wi-Fi: three fan speeds on the unit only. |
| OxyPure Portable (47411) | NuWave's page and manual mention no Wi-Fi or app. |
| OxyPure HEPA 500 Portable (47401, 47402) | Sold as "smart", but the manual describes front-panel control only, with no Wi-Fi or app. |
| Pro-Smart Oven (20901, 20902) and other kitchen appliances | The Pro-Smart oven does use Wi-Fi and NuWave Connect, so it is probably reachable the same way, but it is not an air purifier and none of its functions are mapped. The rest of NuWave's kitchen range (air fryers, induction cooktops, pressure cookers, grills) has no Wi-Fi control that we could find. |

## Sources

- [OxyPure Smart (47010-47013) product page and manuals](https://nuwavenow.com/products/oxypure-smart-air-purifier)
- [47001 manual](https://cdn.shopify.com/s/files/1/0730/0658/0005/files/BM47001.pdf) and [47001-47009 quick start](https://cdn.shopify.com/s/files/1/0730/0658/0005/files/BQ47001-47006-Rev-1-V5-07-21-23-CB_WEB.pdf)
- [OxyPure Zero 47251/47261 quick start](https://cdn.shopify.com/s/files/1/0730/0658/0005/files/BQ47251-47261-Rev1-V8-07-28-23-CB_WEB.pdf) and [47262 manual](https://cdn.shopify.com/s/files/1/0730/0658/0005/files/BM47262-V1-11-08-24-YK.pdf)
- [OxyPure Zero E500 page](https://nuwavenow.com/products/oxypure-zero-e500-smart-air-purifier) and [47351/47361 manual](https://cdn.shopify.com/s/files/1/0730/0658/0005/files/BM47361-Rev1-V7-12-16-24-YK.pdf)
- [OxyPure Zero Plus 47602 manual](https://cdn.shopify.com/s/files/1/0730/0658/0005/files/BM47602-Rev1-V3-11-01-24-YK.pdf)
- [Nuwave Forever 47901 manual](https://cdn.shopify.com/s/files/1/0730/0658/0005/files/BM47901-V1-06-03-26-YK.pdf) and [Forever Plus 47607 manual](https://cdn.shopify.com/s/files/1/0730/0658/0005/files/BM47607-V1-01-15-25-YK.pdf)
- [OxyPure HEPA page](https://www.nuwavenow.com/products/oxypure-hepa-air-purifier), [OxyPure Portable page](https://www.nuwavenow.com/products/oxypure-portable-air-purifier), [HEPA 500 Portable manual](https://cdn.shopify.com/s/files/1/0730/0658/0005/files/BM47401-47402-Rev01-10-29-22-CB_WEB.pdf)
- [Pro-Smart Oven page](https://nuwavenow.com/products/pro-smart) and [manual](https://www.manualslib.com/manual/3267761/Nuwave-20902.html)
- [NuWave Connect on the App Store](https://apps.apple.com/us/app/nuwave-connect/id1442691191)

Checked December 2026. NuWave changes its lineup often, so a model missing here is not necessarily unsupported.
