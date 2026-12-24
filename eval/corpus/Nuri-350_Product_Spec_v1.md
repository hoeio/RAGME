# Nuri-350 Autonomous Mobile Robot – Product Specification

Document revision 1.3, March 2026. Applies to the current production model (v1).

## Overview

The Nuri-350 is an under-ride autonomous mobile robot for moving shelves and pallets of up to 350 kg in warehouses and factories. It is managed by the NaraeFleet platform.

## Performance

| Parameter | Value |
|---|---|
| Rated payload | 350 kg |
| Maximum speed | 1.8 m/s |
| Positioning accuracy | ±10 mm |
| Maximum gradient | 5% |
| Minimum aisle width | 1,100 mm |
| Lift stroke | 60 mm |

The robot uses differential drive and can turn on the spot. It is driven by four DM-48 motors rated at 400 W each.

## Power

| Parameter | Value |
|---|---|
| Battery | 48V 60Ah lithium iron phosphate |
| Runtime | Up to 9 hours on a full charge |
| Charging time, 0 to 80% | 55 minutes |
| Charging time, full charge | 90 minutes |

The robot returns to a Charging Dock CD-10 automatically when its charge falls below a threshold set in NaraeFleet.

## Physical

| Parameter | Value |
|---|---|
| Dimensions (L × W × H) | 980 × 680 × 310 mm |
| Weight including battery | 148 kg |
| Ingress protection | IP54 |
| Operating temperature | 0 to 40 °C |
| Noise level | Below 65 dB |

## Sensing and Communication

Two LM-2 lidar modules, mounted at the front and rear, give 360-degree coverage. The robot communicates over Wi-Fi 6; a private 5G module is available as an option.

## Safety and Certification

The Nuri-350 complies with ISO 3691-4 and carries the CE mark. UL 2271 certification of the battery pack was in progress when this revision was issued.
