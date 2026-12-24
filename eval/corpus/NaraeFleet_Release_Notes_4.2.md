# NaraeFleet 4.2 Release Notes

Release date: 20 October 2026

## Highlights

- The maximum number of robots per site has been raised from 300 to 500.
- A new traffic manager reduced deadlocks by 35% in internal testing.
- Multi-floor operation with elevator integration is available as a beta feature.
- Certificate expiry monitoring is now built in. Administrators are alerted 30 days and 7 days before any platform certificate expires.
- Site dashboards can be exported as scheduled PDF reports.

## Fixes

- FLEET-2291: The mission queue could stall after a robot roamed between Wi-Fi access points.
- FLEET-2307: State of charge was reported incorrectly for prototype 80Ah battery packs.
- FLEET-2318: Charging dock reservations were not released when a mission was cancelled.

## Requirements

- Robot firmware 3.8 or later
- Server operating system Ubuntu 22.04
- PostgreSQL 15

## Upgrading

Sites running version 4.0 or 4.1 can upgrade directly to 4.2. Sites running any 3.x version must first upgrade to 4.0. Allow about 20 minutes of downtime per site for the upgrade.

## Deprecations

REST API v1 will be removed on 30 June 2027. Integrations should move to API v2 before that date. Support for NaraeFleet 4.1 ends on 30 April 2027.

## Known issues

- Elevator integration is not supported on the Nuri-200.
- The map editor does not render correctly in Safari; use Chrome or Edge.
