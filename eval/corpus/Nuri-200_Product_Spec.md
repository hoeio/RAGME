# Nuri-200 Autonomous Mobile Robot – Product Specification

Document revision 2.4, January 2026.

## Overview

The Nuri-200 is a compact under-ride autonomous mobile robot for moving shelves and totes of up to 200 kg in narrow-aisle warehouses. It is managed by the NaraeFleet platform. The Nuri-200 has been in production since 2021.

## Performance

| Parameter | Value |
|---|---|
| Rated payload | 200 kg |
| Maximum speed | 1.5 m/s |
| Positioning accuracy | ±10 mm |
| Maximum gradient | 3% |
| Minimum aisle width | 900 mm |
| Lift stroke | 50 mm |

The robot uses differential drive and is driven by two DM-48 motors rated at 400 W each.

## Power

| Parameter | Value |
|---|---|
| Battery | 48V 40Ah lithium iron phosphate |
| Runtime | Up to 8 hours on a full charge |
| Charging time, 0 to 80% | 45 minutes |
| Charging time, full charge | 75 minutes |

The Nuri-200 uses the same Charging Dock CD-10 as the Nuri-350, so mixed fleets can share docks.

## Physical

| Parameter | Value |
|---|---|
| Dimensions (L × W × H) | 820 × 600 × 280 mm |
| Weight including battery | 96 kg |
| Ingress protection | IP42 |
| Noise level | Below 62 dB |

The robot is designed for indoor use on dry, level floors.

## Sensing and Communication

One LM-2 lidar module at the front gives 270-degree coverage, and two ultrasonic sensors cover the rear. The robot communicates over Wi-Fi 5. A private 5G module is not available for this model.

## Safety and Certification

The Nuri-200 complies with ISO 3691-4 and carries the CE mark.

## Software Support

The Nuri-200 runs robot firmware 3.x and is supported by NaraeFleet 4.x, except for elevator integration.
