---
status: "proposed"
date: 2026-12-14
deciders: Zack Arno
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
because it already existed. It also decided the API's language: Python, with the spike's Node
handlers rewritten before any feature was added. Two things have changed since:

* That App Service is the viewer's fallback, and its deploys have failed since July (issue 11),
  which may retire it.
* The rewrite did not happen. Joining, members, data contracts, corrections and review were all
  added in Node, against ADR-0044. Today the API is about 1,100 lines across 13 routes, with
  over 100 tests.

Which app should the API move to?

## Decision Drivers

* Reach Postgres over its private endpoint from the app that serves the site's `/api`.
* Keep the site's address and a same-origin `/api` (cookies, no CORS).
* The VNet integration is OICT's to do and has the longest wait of the IT dependencies (the
  provider registry design, 2026-11-27). The request names the app it is for, not its language.
* No new cost: the team's shared App Service plan already hosts VNet-integrated apps.
* The team's conventions: Python, and `ocha-stratus` for database access (ADR-0044).
* What the move costs in code before the registry can use Postgres.

## Considered Options

1. The viewer's App Service, `chd-ds-geospatial-impact-viewer` (ADR-0044 as written).
2. A new App Service in the shared plan, named for the provider site, running the API in Python
   as a web application.
3. A new Function App in the shared plan, named for the provider site, running the API in
   Python as functions.
4. A new Function App in the shared plan, running today's Node functions as they are.

## Decision Outcome

Proposed: option 3, a Function App `chd-ds-cda-submission-api` in the shared plan, running the
API in Python, linked as the provider site's backend. Not decided: Zack Arno first heard of a
separate app for the API on 2026-12-14, and whether the registry moves to Postgres now, and so
needs any of this, is his to decide.

The language is ADR-0044's. The Node routes are rewritten in Python first, with their tests and
the same URLs, and run as the site's built-in functions, which Static Web Apps also run in
Python (ADR-0044). The same code then moves to the Function App unchanged, and the registry
moves from blob to Postgres through `ocha-stratus`, behind the interface the routes already use
(ADR-0044's final steps). OICT is asked for outbound VNet integration only, on the same subnet
as the team's other integrated app in that plan. The request names the app, not its language,
so it can go before the rewrite.

A Function App rather than an App Service because the routes keep their shape as functions: the
same Python code runs as the site's built-in functions now and in the Function App later, with
no web framework in between. The request to OICT names an app that serves only the provider
site, and the viewer's fallback can be retired or fixed on its own (issue 11).

Option 4 was this record's first proposal on 2026-12-14, to move sooner. Zack Arno pointed out
the same day that ADR-0044's Python decision stands, so it is rejected below.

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
* Node 20, today's runtime, is no longer supported for Azure Functions. That no longer matters
  once the API is Python.
* An App Service plan needs Always On for the functions not to go idle, and a Function App
  needs a storage account of its own.

### Consequences

* Good, because the API and the pipelines share one language, and database access uses
  `ocha-stratus` (ADR-0044's drivers).
* Good, because the request to OICT can go now, for an app named for what it serves.
* Bad, because the rewrite comes first: about 1,100 lines of routes and their tests, days of
  work with no change a provider can see.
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

### A new App Service running the API in Python

* Good, because it follows the team's conventions.
* Bad, because a web application cannot run as the site's built-in functions, so the Python API
  could only go live once the App Service exists and is linked.

### A new Function App running the API in Python

* Good, because the same code runs as the site's built-in functions now and in the Function App
  later.
* Bad, because the rewrite comes first.

### A new Function App running today's Node functions

* Good, because the move is a deploy and a link, not a rewrite.
* Bad, because it goes against ADR-0044: two languages for the back end, and database access
  written in Node without `ocha-stratus`.
* Bad, because Node 20 is no longer supported for Azure Functions: the code would move to
  Node 22 and be tested again anyway.

## More Information

Amends ADR-0044 on which app runs the API: a Function App of its own, not the viewer's App
Service. ADR-0044's language decision, Python, stands. The network names for the request are in
the team's internal knowledge base, which keeps them out of public repositories.

Microsoft's documentation read on 2026-12-14:
[bring your own functions](https://learn.microsoft.com/en-us/azure/static-web-apps/functions-bring-your-own),
[API support](https://learn.microsoft.com/en-us/azure/static-web-apps/apis-functions),
[APIs overview](https://learn.microsoft.com/en-us/azure/static-web-apps/apis-overview),
[Functions networking](https://learn.microsoft.com/en-us/azure/azure-functions/functions-networking-options),
[supported languages](https://learn.microsoft.com/en-us/azure/azure-functions/supported-languages),
[Node.js reference](https://learn.microsoft.com/en-us/azure/azure-functions/functions-reference-node),
[dedicated plan](https://learn.microsoft.com/en-us/azure/azure-functions/dedicated-plan).
