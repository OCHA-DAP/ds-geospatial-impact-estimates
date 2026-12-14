---
status: "accepted"
date: 2026-12-14
deciders: Zack Arno (delegated to Claude, 2026-12-14)
---

# The provider site's API runs in an app of its own, linked to the site and VNet-integrated

## Context and Problem Statement

ADR-0044 keeps the provider registry on blob behind an interface, with the team's Postgres as
the target once the API runs somewhere that reaches it. Since 2026-09-30 that Postgres accepts
connections only through its private endpoints. The site's built-in functions (Static Web App
managed Functions) cannot join a VNet. So the API has to run in an app that OICT can
VNet-integrate, linked to the site as its backend. The site keeps its address and `/api` stays
on the same origin (ADR-0045).

ADR-0044 named the project's App Service, `chd-ds-geospatial-impact-viewer`, as that app
because it already existed. Two things have changed since:

* That App Service is the viewer's fallback, and its deploys have failed since July (issue 11),
  which may retire it.
* The API was to be rewritten in Python before it grew. It was not: joining, members, data
  contracts, corrections and review were all added in Node. Today it is about 1,100 lines
  across 13 routes, with 96 tests.

Which app should the API move to, and in which language?

## Decision Drivers

* Reach Postgres over its private endpoint from the app that serves the site's `/api`.
* Keep the site's address and a same-origin `/api` (cookies, no CORS).
* The VNet integration is OICT's to do and has the longest wait of the IT dependencies (the
  provider registry design, 2026-11-27). The request names the app it is for.
* No new cost: the team's shared App Service plan already hosts VNet-integrated apps.
* The team's conventions: Python, and `ocha-stratus` for database access.
* What the move costs in code before the registry can use Postgres.

## Considered Options

1. The viewer's App Service, `chd-ds-geospatial-impact-viewer` (ADR-0044 as written).
2. A new App Service in the shared plan, named for the provider site, running a Python rewrite
   of the API (ADR-0044's language decision).
3. A new Function App in the shared plan, named for the provider site, running today's Node
   functions as they are, with the move to Python decided separately.

## Decision Outcome

Chosen option 3 (2026-12-14; Zack Arno left the choice to Claude, "you do it all", and this is
the option recommended to him): a Function App `chd-ds-cda-submission-api` in the shared plan,
linked as the provider site's backend. We create the app, deploy the current functions to it
with as little change as the runtime needs (below), and link it. OICT is asked for outbound
VNet integration only, on the same subnet as the team's other integrated app in that plan. The
registry then moves from blob to Postgres behind the interface the routes already use
(ADR-0044's final steps).

It is the option that reaches Postgres with the least code moved first. The request to OICT
names an app that serves only the provider site. The viewer's fallback can then be retired or
fixed on its own (issue 11).

Checked in Microsoft's documentation on 2026-12-14 (sources below):

* A Static Web App on the Standard plan links an existing Function App "of any plan type" as
  its backend, the Dedicated (App Service) plan included. Linking needs the deploy's
  `api_location` set to empty, so the site's built-in functions go; a site has one linked
  Function App, and its routes keep the `/api` prefix.
* Linking puts an identity provider on the Function App, "Azure Static Web Apps (Linked)", which
  lets through only traffic that comes through the site, and passes the site's user to the
  functions. The Function App must not restrict its inbound side by IP address, private
  endpoint or service endpoint: "network isolated backends are not supported". So the request
  to OICT is for outbound integration only.
* Regional VNet integration is outbound, reaches private endpoints, and uses the network's DNS
  (the private zone `privatelink.postgres.database.azure.com`). The app and the network must be
  in the same region.
* Node 20 is no longer a supported runtime for Azure Functions: the app runs Node 22, and the
  functions are tested on it before the move. Their `function.json` layout (the v3 model) is
  supported on Node 22.
* An App Service plan needs Always On for the functions not to go idle, and a Function App
  needs a storage account of its own.

### Consequences

* Good, because the request to OICT can go now, for an app named for what it serves.
* Good, because today's functions and their tests move with little change.
* Bad, because the API stays in Node for longer, against ADR-0044's one-language decision. Its
  database access will not use `ocha-stratus`.
* Bad, because the site and its API become two resources to deploy and keep in step.
* Bad, because pull-request previews lose the API: a linked backend cannot serve a Static Web
  Apps pull-request environment, and with `api_location` empty a preview has no built-in
  functions either. Changes to the API are tested before merging by the route tests and the
  browser walks, which run the real routes on a registry held in memory. This holds for any
  option that reaches Postgres through a linked backend, so it does not decide between them.
* Neutral, to test before the switch: the documentation says nothing of the site's own sign-in
  cookies passing through the linked proxy.

## Pros and Cons of the Options

### The viewer's App Service

* Good, because it exists, in the shared plan.
* Bad, because it is the viewer's fallback, and retiring that would take the API with it.
* Bad, because its deploys have failed since July (issue 11).

### A new App Service running a Python rewrite

* Good, because it follows the team's conventions, and the API and the pipelines share one
  language (ADR-0044's drivers).
* Bad, because the rewrite of the API and its tests comes before the move: weeks with no change
  a provider can see.

### A new Function App running today's Node functions

* Good, because the move is a deploy and a link, not a rewrite.
* Neutral, because the Python question stays open, to be decided on its own.
* Bad, because of the Consequences above.

## More Information

Amends ADR-0044 on which app runs the API, and reopens its language decision rather than
settling it. The network names for the request are in the team's internal knowledge base,
which keeps them out of public repositories.

Microsoft's documentation read on 2026-12-14:
[bring your own functions](https://learn.microsoft.com/en-us/azure/static-web-apps/functions-bring-your-own),
[API support](https://learn.microsoft.com/en-us/azure/static-web-apps/apis-functions),
[APIs overview](https://learn.microsoft.com/en-us/azure/static-web-apps/apis-overview),
[Functions networking](https://learn.microsoft.com/en-us/azure/azure-functions/functions-networking-options),
[supported languages](https://learn.microsoft.com/en-us/azure/azure-functions/supported-languages),
[Node.js reference](https://learn.microsoft.com/en-us/azure/azure-functions/functions-reference-node),
[dedicated plan](https://learn.microsoft.com/en-us/azure/azure-functions/dedicated-plan).
