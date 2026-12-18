import {
  mkdirSync,
  readFileSync,
  readdirSync,
  writeFileSync,
} from 'node:fs'
import { dirname, extname, join, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import { createElement } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'

const projectRoot = resolve(dirname(fileURLToPath(import.meta.url)), '..')
const distDirectory = join(projectRoot, 'dist')
const publicDirectory = join(projectRoot, 'public')
const writeupsDirectory = join(projectRoot, 'src', 'writeups')
const portfolio = JSON.parse(
  readFileSync(join(projectRoot, 'src', 'data', 'portfolio.json'), 'utf8'),
)
const { activities, interests, press = [], profile } = portfolio

const HOME_DESCRIPTION = profile.description
const WRITEUPS_DESCRIPTION =
  '직접 만든 서비스, 분석한 취약점, 읽은 보안 논문과 실습 기록을 모았습니다. 무엇을 시도했고 어디서 막혔으며 어떻게 확인했는지 기록합니다.'
const ROBOTS_CONTENT =
  'User-agent: *\nAllow: /\n\nSitemap: https://luxferre.cc/sitemap.xml\n'
const HEAD_START = '<!-- seo-head:start -->'
const HEAD_END = '<!-- seo-head:end -->'
const STATIC_START = '<!-- seo-static:start -->'
const STATIC_END = '<!-- seo-static:end -->'

function escapeHtml(value) {
  return String(value)
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;')
    .replaceAll("'", '&#39;')
}

function escapeXml(value) {
  return escapeHtml(value)
}

function escapeJsonForHtml(value) {
  return JSON.stringify(value).replaceAll('<', '\\u003c')
}

function stripWrappingQuotes(value) {
  return value.replace(/^["']|["']$/g, '')
}

function parseFrontmatterValue(value) {
  if (value.startsWith('[') && value.endsWith(']')) {
    return value
      .slice(1, -1)
      .split(',')
      .map((item) => stripWrappingQuotes(item.trim()))
      .filter(Boolean)
  }

  return stripWrappingQuotes(value.trim())
}

function parseWriteup(fileName) {
  const raw = readFileSync(join(writeupsDirectory, fileName), 'utf8').replaceAll(
    '\r\n',
    '\n',
  )
  const match = raw.match(/^---\n([\s\S]*?)\n---\n?([\s\S]*)$/)

  if (!match) {
    throw new Error(`Invalid frontmatter in ${fileName}`)
  }

  const metadata = Object.fromEntries(
    match[1]
      .split('\n')
      .filter(Boolean)
      .map((line) => {
        const separator = line.indexOf(':')
        if (separator === -1) {
          throw new Error(`Invalid frontmatter line in ${fileName}: ${line}`)
        }
        const key = line.slice(0, separator).trim()
        const value = line.slice(separator + 1).trim()
        return [key, parseFrontmatterValue(value)]
      }),
  )
  const slug = fileName.slice(0, -extname(fileName).length)

  if (!metadata.title || !metadata.date || !metadata.summary) {
    throw new Error(`title, date, and summary are required in ${fileName}`)
  }
  if (slug.includes('..') || /[\\/]/.test(slug)) {
    throw new Error(`Unsafe writeup slug: ${slug}`)
  }

  return {
    slug,
    title: String(metadata.title),
    date: String(metadata.date),
    category: String(metadata.category ?? '블로그/기술문서'),
    tags: Array.isArray(metadata.tags) ? metadata.tags : [],
    difficulty: String(metadata.difficulty ?? 'Practice'),
    readTime: String(metadata.readTime ?? ''),
    summary: String(metadata.summary),
    content: match[2].trim(),
  }
}

const writeups = readdirSync(writeupsDirectory)
  .filter((fileName) => extname(fileName).toLowerCase() === '.md')
  .map(parseWriteup)
  .sort((left, right) => right.date.localeCompare(left.date))

function writeupPath(slug) {
  return `/writeups/${encodeURIComponent(slug)}/`
}

function routeMetadata(route) {
  if (route.kind === 'home') {
    return {
      canonical: `${profile.siteUrl}/`,
      description: HOME_DESCRIPTION,
      ogDescription: profile.shortDescription,
      ogType: 'profile',
      robots: 'index,follow,max-snippet:-1,max-image-preview:large,max-video-preview:-1',
      title: `${profile.name} | ${profile.title}`,
    }
  }

  if (route.kind === 'about') {
    return {
      canonical: `${profile.siteUrl}/about/`,
      description: `${profile.name}의 수상, 취약점 제보(CVE), CTF, 경력 기록`,
      ogDescription: `${profile.name}의 수상, 취약점 제보(CVE), CTF, 경력 기록`,
      ogType: 'profile',
      robots: 'index,follow,max-snippet:-1,max-image-preview:large,max-video-preview:-1',
      title: 'About · 수상 및 경력 | 정민기',
    }
  }

  if (route.kind === 'writeups') {
    return {
      canonical: `${profile.siteUrl}/writeups/`,
      description: WRITEUPS_DESCRIPTION,
      ogDescription: WRITEUPS_DESCRIPTION,
      ogType: 'website',
      robots: 'index,follow,max-snippet:-1,max-image-preview:large,max-video-preview:-1',
      title: '연구 노트 | 정민기',
    }
  }

  if (route.kind === 'article') {
    return {
      canonical: `${profile.siteUrl}${writeupPath(route.writeup.slug)}`,
      description: route.writeup.summary,
      ogDescription: route.writeup.summary,
      ogType: 'article',
      robots: 'index,follow,max-snippet:-1,max-image-preview:large,max-video-preview:-1',
      title: `${route.writeup.title} | 정민기 정보보안 포트폴리오`,
    }
  }

  return {
    canonical: `${profile.siteUrl}/404.html`,
    description: '요청한 페이지 없음',
    ogDescription: '요청한 페이지 없음',
    ogType: 'website',
    robots: 'noindex,follow',
    title: `페이지 없음 | ${profile.siteName}`,
  }
}

function structuredData(route, metadata) {
  const websiteId = `${profile.siteUrl}/#website`
  const personId = `${profile.siteUrl}/#person`

  if (route.kind === 'home') {
    return {
      '@context': 'https://schema.org',
      '@graph': [
        {
          '@type': 'WebSite',
          '@id': websiteId,
          url: `${profile.siteUrl}/`,
          name: profile.siteName,
          alternateName: '정민기 공식 포트폴리오',
          inLanguage: 'ko-KR',
        },
        {
          '@type': 'ProfilePage',
          '@id': `${profile.siteUrl}/#profilepage`,
          url: `${profile.siteUrl}/`,
          name: metadata.title,
          isPartOf: { '@id': websiteId },
          mainEntity: { '@id': personId },
          inLanguage: 'ko-KR',
        },
        {
          '@type': 'Person',
          '@id': personId,
          name: profile.name,
          alternateName: profile.romanizedName,
          url: `${profile.siteUrl}/`,
          description: profile.description,
          affiliation: {
            '@type': 'CollegeOrUniversity',
            name: profile.university,
            url: profile.schoolUrl,
          },
          knowsAbout: interests,
          sameAs: [profile.github],
          award: activities.map((activity) => activity.name),
          subjectOf: activities.flatMap((activity) =>
            activity.articleTitle && activity.evidenceUrl
              ? [
                  {
                    '@type': 'NewsArticle',
                    name: activity.articleTitle,
                    url: activity.evidenceUrl,
                  },
                ]
              : [],
          ),
        },
      ],
    }
  }

  if (route.kind === 'writeups') {
    return {
      '@context': 'https://schema.org',
      '@type': 'CollectionPage',
      '@id': `${metadata.canonical}#collection`,
      url: metadata.canonical,
      name: metadata.title,
      description: metadata.description,
      isPartOf: { '@id': websiteId },
      author: { '@id': personId },
      inLanguage: 'ko-KR',
    }
  }

  if (route.kind === 'about') {
    return {
      '@context': 'https://schema.org',
      '@type': 'AboutPage',
      '@id': `${metadata.canonical}#about`,
      url: metadata.canonical,
      name: metadata.title,
      isPartOf: { '@id': websiteId },
      mainEntity: { '@id': personId },
      inLanguage: 'ko-KR',
    }
  }

  if (route.kind === 'article') {
    return {
      '@context': 'https://schema.org',
      '@type': 'Article',
      '@id': `${metadata.canonical}#article`,
      url: metadata.canonical,
      headline: route.writeup.title,
      description: route.writeup.summary,
      datePublished: route.writeup.date,
      inLanguage: 'ko-KR',
      keywords: route.writeup.tags,
      author: { '@id': personId },
      isPartOf: { '@id': websiteId },
      mainEntityOfPage: metadata.canonical,
    }
  }

  return null
}

function renderHead(route) {
  const metadata = routeMetadata(route)
  const jsonLd = structuredData(route, metadata)
  const articleDate =
    route.kind === 'article'
      ? `\n    <meta property="article:published_time" content="${escapeHtml(route.writeup.date)}" />`
      : ''
  const profileMeta =
    route.kind === 'home'
      ? '\n    <meta property="profile:first_name" content="민기" />\n    <meta property="profile:last_name" content="정" />'
      : ''
  const jsonLdTag = jsonLd
    ? `\n    <script id="portfolio-json-ld" type="application/ld+json">${escapeJsonForHtml(jsonLd)}</script>`
    : ''

  return `${HEAD_START}
    <title>${escapeHtml(metadata.title)}</title>
    <meta name="description" content="${escapeHtml(metadata.description)}" />
    <meta name="author" content="${escapeHtml(profile.name)}" />
    <meta name="robots" content="${metadata.robots}" />
    <link rel="canonical" href="${metadata.canonical}" />
    <meta property="og:type" content="${metadata.ogType}" />
    <meta property="og:locale" content="ko_KR" />
    <meta property="og:site_name" content="${escapeHtml(profile.siteName)}" />
    <meta property="og:title" content="${escapeHtml(metadata.title)}" />
    <meta property="og:description" content="${escapeHtml(metadata.ogDescription)}" />
    <meta property="og:url" content="${metadata.canonical}" />
    <meta property="og:image" content="${profile.siteUrl}${profile.ogImage}" />
    <meta property="og:image:width" content="1200" />
    <meta property="og:image:height" content="630" />
    <meta property="og:image:alt" content="정민기 대전대학교 AISW학부 Security AI CTF 포트폴리오" />${profileMeta}${articleDate}
    <meta name="twitter:card" content="summary_large_image" />
    <meta name="twitter:title" content="${escapeHtml(metadata.title)}" />
    <meta name="twitter:description" content="${escapeHtml(metadata.ogDescription)}" />
    <meta name="twitter:image" content="${profile.siteUrl}${profile.ogImage}" />
    <meta name="twitter:image:alt" content="정민기 대전대학교 AISW학부 Security AI CTF 포트폴리오" />${jsonLdTag}
    ${HEAD_END}`
}

function renderStaticHeader() {
  return `<header class="masthead">
      <div class="wrap masthead-inner">
        <a class="site-title" href="/"><span class="site-title-name">${escapeHtml(profile.name)}</span><span class="site-title-tagline">${escapeHtml(profile.romanizedName)} · 정보보안 연구 노트</span></a>
        <nav aria-label="주요 메뉴" class="main-nav">
          <a href="/">홈</a>
          <a href="/writeups/">글</a>
          <a href="/about/">About</a>
          <a href="${profile.github}" rel="noopener noreferrer">GitHub</a>
          <a href="mailto:${profile.email}">연락</a>
        </nav>
      </div>
    </header>`
}

function renderStaticFooter() {
  return `<footer class="site-footer">
      <div class="wrap">© 2026 ${escapeHtml(profile.name)} · luxferre.cc</div>
    </footer>`
}

function sortedWriteups() {
  return [...writeups].sort((a, b) => b.date.localeCompare(a.date))
}

function renderPostSummary(writeup) {
  return `<article class="post-summary">
          <h2 class="entry-title"><a href="${writeupPath(writeup.slug)}">${escapeHtml(writeup.title)}</a></h2>
          <p class="entry-meta"><time datetime="${writeup.date}">${escapeHtml(writeup.date)}</time> · ${escapeHtml(writeup.category)}</p>
          <p class="entry-summary">${escapeHtml(writeup.summary)}</p>
        </article>`
}

function renderStaticSidebar(includeProfile) {
  const counts = new Map()
  for (const writeup of writeups) counts.set(writeup.category, (counts.get(writeup.category) ?? 0) + 1)
  const categories = [...counts.entries()]
    .map(([category, count]) => `<li><a href="/writeups/?category=${encodeURIComponent(category)}">${escapeHtml(category)}</a><span class="count">${count}</span></li>`)
    .join('')
  const recent = sortedWriteups()
    .slice(0, 5)
    .map((writeup) => `<li><a href="${writeupPath(writeup.slug)}">${escapeHtml(writeup.title)}</a></li>`)
    .join('')
  let extra = ''
  if (includeProfile) {
    extra = ['CTF/Wargame', '경력/공모전']
      .map((category) => {
        const results = activities.filter((activity) => activity.category === category)
        if (!results.length) return ''
        return `<section class="widget"><h2 class="widget-title">${category === 'CTF/Wargame' ? 'CTF' : '수상 · CVE'}</h2><ul>${results.map((result) => `<li>${escapeHtml(result.name)}</li>`).join('')}</ul></section>`
      })
      .join('')
    if (press.length) {
      extra += `<section class="widget"><h2 class="widget-title">보도</h2><ul>${press.map((item) => `<li><a href="${escapeHtml(item.url)}" rel="noopener noreferrer">${escapeHtml(item.title)}</a><span class="widget-sub">${escapeHtml(item.outlet)} · ${escapeHtml(item.date)}</span></li>`).join('')}</ul></section>`
    }
  }
  return `<aside class="sidebar" aria-label="사이드바">
        <section class="widget"><h2 class="widget-title">카테고리</h2><ul>${categories}</ul></section>
        <section class="widget"><h2 class="widget-title">최근 글</h2><ul>${recent}</ul></section>${extra}
      </aside>`
}

function renderPage(main, includeProfile = false) {
  return `${STATIC_START}
    <div class="site">
    ${renderStaticHeader()}
    <div class="wrap layout">
      ${main}
      ${renderStaticSidebar(includeProfile)}
    </div>
    ${renderStaticFooter()}
    </div>
    ${STATIC_END}`
}

function renderHome() {
  const recent = sortedWriteups().slice(0, 6).map(renderPostSummary).join('\n')
  return renderPage(`<main class="content">
      <section class="intro" aria-label="소개">
        <img class="intro-photo" src="/profile.webp" alt="${escapeHtml(profile.name)} 프로필 사진" width="360" height="453" />
        <div>
          <h1 class="intro-name">${escapeHtml(profile.name)}</h1>
          <p class="intro-affiliation">${escapeHtml(profile.affiliation)}</p>
          <p class="intro-summary">정보보안 연구 · 취약점 분석 · CTF · AI 프로젝트</p>
        </div>
      </section>
      <h2 class="section-label">최근 글</h2>
      ${recent}
      <p class="more-link"><a href="/writeups/">모든 글 보기 (${writeups.length}) →</a></p>
    </main>`)
}

function groupActivities() {
  const groups = [
    { title: '취약점 제보 · CVE', items: [] },
    { title: '수상', items: [] },
    { title: 'CTF', items: [] },
    { title: '경력 · 활동', items: [] },
  ]
  for (const activity of activities) {
    if (activity.name.includes('CVE')) groups[0].items.push(activity)
    else if (activity.category === 'CTF/Wargame') groups[2].items.push(activity)
    else if (/(상|Award)$/.test(activity.name)) groups[1].items.push(activity)
    else groups[3].items.push(activity)
  }
  return groups.filter((group) => group.items.length > 0)
}

function renderAbout() {
  const groups = groupActivities()
    .map((group) => `<section class="about-group"><h2 class="about-group-title">${escapeHtml(group.title)}</h2><ul class="about-list">${group.items
      .map((item) => `<li><span class="about-item-name">${escapeHtml(item.name)}</span>${item.displayDate ? `<span class="about-item-date">${escapeHtml(item.displayDate)}</span>` : ''}${item.description && item.description !== item.name ? `<span class="about-item-desc">${escapeHtml(item.description)}</span>` : ''}</li>`)
      .join('')}</ul></section>`)
    .join('')
  const pressGroup = press.length
    ? `<section class="about-group"><h2 class="about-group-title">보도</h2><ul class="about-list">${press.map((item) => `<li><a class="about-item-name" href="${escapeHtml(item.url)}" rel="noopener noreferrer">${escapeHtml(item.title)}</a><span class="about-item-date">${escapeHtml(item.outlet)} · ${escapeHtml(item.date)}</span></li>`).join('')}</ul></section>`
    : ''
  return renderPage(`<main class="content">
      <h1 class="page-title">About</h1>
      <p class="page-description">${escapeHtml(profile.affiliation)} ${escapeHtml(profile.name)}의 수상, 취약점 제보, CTF, 경력 기록입니다.</p>
      ${groups}${pressGroup}
    </main>`)
}

function renderWriteupList() {
  const cards = sortedWriteups().map(renderPostSummary).join('\n')
  return renderPage(`<main class="content">
      <h1 class="page-title">글</h1>
      <p class="page-description">${WRITEUPS_DESCRIPTION}</p>
      <section aria-label="글 목록">${cards}</section>
    </main>`)
}

function renderMarkdown(markdown) {
  return renderToStaticMarkup(
    createElement(
      ReactMarkdown,
      {
        remarkPlugins: [remarkGfm],
        components: {
          table: ({ children, ...props }) =>
            createElement(
              'div',
              {
                className: 'markdown-table-scroll',
                role: 'region',
                'aria-label': '본문 표 · 좌우 스크롤',
                tabIndex: 0,
              },
              createElement('table', props, children),
            ),
        },
      },
      markdown,
    ),
  )
}

function renderArticle(writeup) {
  return renderPage(`<main class="content">
      <article class="post">
        <header class="entry-header">
          <h1 class="entry-title">${escapeHtml(writeup.title)}</h1>
          <p class="entry-meta"><time datetime="${writeup.date}">${escapeHtml(writeup.date)}</time> · ${escapeHtml(writeup.category)} · ${escapeHtml(writeup.readTime)}</p>
        </header>
        <p class="entry-lead">${escapeHtml(writeup.summary)}</p>
        <div class="markdown-body">${renderMarkdown(writeup.content)}</div>
        <p class="entry-tags">${writeup.tags.map((tag) => `<span>#${escapeHtml(tag)}</span>`).join('')}</p>
      </article>
    </main>`)
}

function renderNotFound() {
  return renderPage(`<main class="content">
      <h1 class="page-title">페이지 없음</h1>
      <p class="page-description">주소가 변경되었거나 존재하지 않는 페이지입니다.</p>
      <p class="more-link"><a href="/">정민기 포트폴리오 홈으로 이동</a></p>
    </main>`)
}

function replaceMarkedContent(document, start, end, replacement) {
  const startIndex = document.indexOf(start)
  const endIndex = document.indexOf(end)
  if (startIndex === -1 || endIndex === -1 || endIndex < startIndex) {
    throw new Error(`Missing document markers: ${start} / ${end}`)
  }
  return `${document.slice(0, startIndex)}${replacement}${document.slice(endIndex + end.length)}`
}

function renderDocument(template, route) {
  const staticContent =
    route.kind === 'home'
      ? renderHome()
      : route.kind === 'about'
        ? renderAbout()
        : route.kind === 'writeups'
        ? renderWriteupList()
        : route.kind === 'article'
          ? renderArticle(route.writeup)
          : renderNotFound()
  let document = replaceMarkedContent(
    template,
    HEAD_START,
    HEAD_END,
    renderHead(route),
  )
  document = replaceMarkedContent(
    document,
    STATIC_START,
    STATIC_END,
    staticContent,
  )
  return document
}

function writeDocument(relativePath, content) {
  const outputPath = join(distDirectory, relativePath)
  mkdirSync(dirname(outputPath), { recursive: true })
  writeFileSync(outputPath, content, 'utf8')
}

function renderSitemap() {
  const urls = [
    `${profile.siteUrl}/`,
    `${profile.siteUrl}/about/`,
    `${profile.siteUrl}/writeups/`,
    ...writeups.map(
      (writeup) => `${profile.siteUrl}${writeupPath(writeup.slug)}`,
    ),
  ]
  return `<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n${urls
    .map((url) => `  <url>\n    <loc>${escapeXml(url)}</loc>\n  </url>`)
    .join('\n')}\n</urlset>\n`
}

const template = readFileSync(join(distDirectory, 'index.html'), 'utf8')
writeDocument('index.html', renderDocument(template, { kind: 'home' }))
writeDocument(join('about', 'index.html'), renderDocument(template, { kind: 'about' }))
writeDocument(
  join('writeups', 'index.html'),
  renderDocument(template, { kind: 'writeups' }),
)

for (const writeup of writeups) {
  writeDocument(
    join('writeups', writeup.slug, 'index.html'),
    renderDocument(template, { kind: 'article', writeup }),
  )
}

const notFoundDocument = renderDocument(template, { kind: 'not-found' }).replace(
  /\s*<script type="module"[^>]*><\/script>/g,
  '',
)
writeDocument('404.html', notFoundDocument)

const sitemap = renderSitemap()
writeDocument('sitemap.xml', sitemap)
writeDocument('robots.txt', ROBOTS_CONTENT)
writeFileSync(join(publicDirectory, 'sitemap.xml'), sitemap, 'utf8')
writeFileSync(join(publicDirectory, 'robots.txt'), ROBOTS_CONTENT, 'utf8')

console.log(
  `Generated static SEO output for ${writeups.length + 2} indexable routes, sitemap.xml, robots.txt, and 404.html.`,
)
