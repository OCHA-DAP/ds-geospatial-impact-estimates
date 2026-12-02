# Provider site (CDA submission app)

The provider side deploys on its own Static Web App, `chd-ds-web-cda-submission-test`, at
https://cda-submission-test.unocha.org. This folder is that site: static pages under
`form-spike/` (the root serves the sign-in page, see `staticwebapp.config.json`), no build step,
no viewer. The API is the Functions in `api-spike/`. `cda-deploy.yml` deploys both.
