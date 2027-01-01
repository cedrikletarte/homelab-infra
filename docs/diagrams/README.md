# Architecture diagrams

The server in four views, written in [D2](https://d2lang.com). They show what runs today; what is
only planned is dashed. The values and the reasons are in
[`architecture.md`](../new-server/architecture.md).

The colour of a border says who can reach a service: **orange** from the Internet, **blue** from the
home network and the VPN only, **grey** from other services only.

| View | Answers |
|---|---|
| [`overview.d2`](overview.d2) | What runs, and where? |
| [`access.d2`](access.d2) | How does a request reach a service? |
| [`services.d2`](services.d2) | How do the applications work together? |
| [`operations.d2`](operations.d2) | How is it deployed, watched and backed up? |

## Change a diagram

1. Edit the view. The colours and shapes are in `common.d2`.
2. `./render.sh` (needs Podman or Docker), then commit the `.d2` and `rendered/` together: nothing renders
   them in CI.

A new application is one line in its VM's block of `overview.d2`:

    grafana: Grafana {class: [app; private]; icon: icons/grafana.svg}

Its logo goes in `icons/`, from [Dashboard Icons](https://dashboardicons.com). This repo is public: no
address, domain or user name in a diagram.

## Overview

![Overview](rendered/overview.svg)

## Access

![Access](rendered/access.svg)

## Services

![Services](rendered/services.svg)

## Operations

![Operations](rendered/operations.svg)

## Logos

From [Dashboard Icons](https://github.com/homarr-labs/dashboard-icons) (Apache 2.0), and
[Lucide](https://lucide.dev) (ISC) for the `lucide-*` ones. The logos remain their owners' trademarks.
