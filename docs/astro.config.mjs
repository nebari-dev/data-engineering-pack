import { defineConfig } from 'astro/config';
import starlight from '@astrojs/starlight';
import { nebari } from '@nebari/starlight';
import remarkBaseLinks from './src/plugins/remark-base-links';

// Deploy conventions, set by .github/workflows/docs.yml (PACK_SLUG: data-engineering-pack):
//
//   main    SITE=https://packs.nebari.dev                         BASE=/data-engineering-pack/
//   preview SITE=https://<branch>.data-engineering-pack.pages.dev  BASE=/
//
// The `site` default mirrors the production origin so a plain `npm run build`
// still emits correct canonical URLs and a sitemap. `base` stays `/` by default
// so the dev server and local previews serve from the root.
const SITE = process.env.SITE || 'https://packs.nebari.dev';
const BASE = process.env.BASE || '/';

export default defineConfig({
  base: BASE,
  site: SITE,
  integrations: [
    starlight({
      title: 'Nebari Data Engineering Pack',
      description:
        'Airflow orchestration and OpenLineage lineage in Marquez, with NebariApp routing, TLS, and Keycloak SSO.',
      // Shared Nebari identity (brand colors, fonts, logo, favicon, footer, and
      // GitHub social link) comes from the @nebari/starlight theme plugin.
      plugins: [
        nebari({
          logoHref: 'https://packs.nebari.dev/',
          githubHref: 'https://github.com/nebari-dev/data-engineering-pack',
        }),
      ],
      editLink: {
        // Starlight appends src/content/docs/<file>.md to this base, so it
        // points at the Astro project root inside the repo.
        baseUrl: 'https://github.com/nebari-dev/data-engineering-pack/edit/main/docs/',
      },
      lastUpdated: true,
      sidebar: [
        {
          label: 'Documentation',
          items: [
            { label: 'Introduction', link: '/' },
            { label: 'Quickstart', link: '/quickstart/' },
            { label: 'Installation', link: '/installation/' },
            { label: 'Local Development', link: '/local-development/' },
            { label: 'Troubleshooting', link: '/troubleshooting/' },
          ],
        },
        {
          label: 'Guides',
          items: [
            { label: 'Deployment Profiles', link: '/deployment/' },
            { label: 'Airflow', link: '/airflow/' },
            { label: 'OpenLineage and Marquez', link: '/lineage/' },
            { label: 'Auth Flow', link: '/auth-flow/' },
            { label: 'Operations', link: '/operations/' },
          ],
        },
        {
          label: 'Reference',
          items: [
            { label: 'Configuration', link: '/configuration/' },
            { label: 'Architecture', link: '/architecture/' },
            { label: 'CI/CD and Releasing', link: '/ci-cd/' },
          ],
        },
      ],
    }),
  ],
  markdown: {
    remarkPlugins: [[remarkBaseLinks, { base: BASE }]],
  },
});
