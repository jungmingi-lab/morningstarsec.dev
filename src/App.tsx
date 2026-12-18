import { useEffect, useMemo, useState, type MouseEvent } from 'react'
import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import {
  activities,
  interests,
  press,
  profile,
} from './data/portfolio'
import {
  WRITEUP_CATEGORIES,
  writeups,
  type Writeup,
} from './lib/writeups'

type Route = {
  page: 'home' | 'writeups' | 'about'
  slug?: string
  category?: string
}

type Activity = (typeof activities)[number]

// About page groups: CVE reports, awards, CTF results, and roles.
function groupActivities() {
  const groups: { title: string; items: Activity[] }[] = [
    { title: '취약점 제보 · CVE', items: [] },
    { title: '수상', items: [] },
    { title: 'CTF', items: [] },
    { title: '경력 · 활동', items: [] },
  ]
  for (const activity of activities) {
    const category = 'category' in activity ? activity.category : undefined
    if (activity.name.includes('CVE')) groups[0].items.push(activity)
    else if (category === 'CTF/Wargame') groups[2].items.push(activity)
    else if (/(상|Award)$/.test(activity.name)) groups[1].items.push(activity)
    else groups[3].items.push(activity)
  }
  return groups.filter((group) => group.items.length > 0)
}
const writeupsDescription =
  '직접 만든 서비스, 분석한 취약점, 읽은 보안 논문과 실습 기록을 모았습니다. 무엇을 시도했고 어디서 막혔으며 어떻게 확인했는지 기록합니다.'

function readRoute(): Route {
  const path = window.location.pathname.replace(/\/+$/, '') || '/'

  if (path === '/about') {
    return { page: 'about' }
  }

  if (path === '/writeups') {
    const category = new URLSearchParams(window.location.search).get('category') ?? undefined
    return { page: 'writeups', category }
  }

  if (path.startsWith('/writeups/')) {
    return {
      page: 'writeups',
      slug: decodeURIComponent(path.replace('/writeups/', '')),
    }
  }

  return { page: 'home' }
}

function formatDate(value: string) {
  return new Intl.DateTimeFormat('ko-KR', {
    dateStyle: 'long',
  }).format(new Date(`${value}T00:00:00`))
}

function writeupPath(slug: string) {
  return `/writeups/${encodeURIComponent(slug)}`
}

function categoryPath(category: string) {
  return `/writeups/?category=${encodeURIComponent(category)}`
}

const sortedWriteups = [...writeups].sort((a, b) => b.date.localeCompare(a.date))

function canonicalForRoute(route: Route) {
  if (route.page === 'home') {
    return `${profile.siteUrl}/`
  }

  if (route.page === 'about') {
    return `${profile.siteUrl}/about/`
  }

  return route.slug
    ? `${profile.siteUrl}${writeupPath(route.slug)}/`
    : `${profile.siteUrl}/writeups/`
}

function setMetaContent(selector: string, content: string) {
  document.head.querySelector<HTMLMetaElement>(selector)?.setAttribute('content', content)
}

function buildStructuredData(route: Route, selectedWriteup?: Writeup) {
  const canonical = canonicalForRoute(route)
  const websiteId = `${profile.siteUrl}/#website`
  const personId = `${profile.siteUrl}/#person`

  if (route.page === 'home') {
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
          name: `정민기 | ${profile.title}`,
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

  if (route.page === 'about') {
    return {
      '@context': 'https://schema.org',
      '@type': 'AboutPage',
      '@id': `${canonical}#about`,
      url: canonical,
      name: `About | ${profile.name}`,
      isPartOf: { '@id': websiteId },
      mainEntity: { '@id': personId },
      inLanguage: 'ko-KR',
    }
  }

  if (selectedWriteup && route.slug) {
    return {
      '@context': 'https://schema.org',
      '@type': 'Article',
      '@id': `${canonical}#article`,
      url: canonical,
      headline: selectedWriteup.title,
      description: selectedWriteup.summary,
      datePublished: selectedWriteup.date,
      inLanguage: 'ko-KR',
      keywords: selectedWriteup.tags,
      author: { '@id': personId },
      isPartOf: { '@id': websiteId },
      mainEntityOfPage: canonical,
    }
  }

  return {
    '@context': 'https://schema.org',
    '@type': 'CollectionPage',
    '@id': `${canonical}#collection`,
    url: canonical,
    name: '연구 노트',
    description: writeupsDescription,
    isPartOf: { '@id': websiteId },
    author: { '@id': personId },
    inLanguage: 'ko-KR',
  }
}

function Seo({ route }: { route: Route }) {
  useEffect(() => {
    const selectedWriteup = route.slug
      ? writeups.find((writeup) => writeup.slug === route.slug)
      : undefined
    const title = selectedWriteup
      ? `${selectedWriteup.title} | 정민기 정보보안 포트폴리오`
      : route.page === 'writeups'
        ? '연구 노트 | 정민기'
        : route.page === 'about'
          ? 'About · 수상 및 경력 | 정민기'
          : `정민기 | ${profile.title}`
    const description = selectedWriteup
      ? selectedWriteup.summary
      : route.page === 'writeups'
        ? writeupsDescription
        : profile.description
    const canonical = canonicalForRoute(route)

    document.documentElement.lang = 'ko'
    document.title = title
    document.head
      .querySelector<HTMLLinkElement>('link[rel="canonical"]')
      ?.setAttribute('href', canonical)
    setMetaContent('meta[name="description"]', description)
    setMetaContent('meta[property="og:type"]', selectedWriteup ? 'article' : route.page === 'home' ? 'profile' : 'website')
    setMetaContent('meta[property="og:title"]', title)
    setMetaContent('meta[property="og:description"]', description)
    setMetaContent('meta[property="og:url"]', canonical)
    setMetaContent('meta[name="twitter:title"]', title)
    setMetaContent('meta[name="twitter:description"]', description)

    const jsonLd = document.head.querySelector<HTMLScriptElement>('#portfolio-json-ld')
    if (jsonLd) {
      jsonLd.textContent = JSON.stringify(buildStructuredData(route, selectedWriteup))
    }
  }, [route])

  return null
}

function App() {
  const [route, setRoute] = useState<Route>(() => readRoute())

  useEffect(() => {
    const handlePopState = () => setRoute(readRoute())
    window.addEventListener('popstate', handlePopState)
    return () => window.removeEventListener('popstate', handlePopState)
  }, [])

  // Client-side navigation for every same-origin link (header, lists, sidebar, markdown).
  const handleLinkClick = (event: MouseEvent<HTMLDivElement>) => {
    if (event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) {
      return
    }
    const anchor = (event.target as HTMLElement).closest('a')
    const href = anchor?.getAttribute('href')
    if (!anchor || !href || !href.startsWith('/') || href.startsWith('//') || anchor.target) {
      return
    }
    if (!(href === '/' || href.startsWith('/writeups') || href.startsWith('/about'))) {
      return
    }
    event.preventDefault()
    window.history.pushState({}, '', href)
    setRoute(readRoute())
    window.scrollTo({ top: 0 })
  }

  return (
    <div className="site" onClick={handleLinkClick}>
      <a className="skip-link" href="#main-content">본문으로 바로가기</a>
      <Seo route={route} />
      <Header route={route} />
      <div className="wrap layout">
        {route.page === 'writeups' ? <WriteupsPage route={route} /> : route.page === 'about' ? <AboutPage /> : <HomePage />}
        <Sidebar route={route} />
      </div>
      <Footer />
    </div>
  )
}

function Header({ route }: { route: Route }) {
  return (
    <header className="masthead">
      <div className="wrap masthead-inner">
        <a className="site-title" href="/">
          <span className="site-title-name">{profile.name}</span>
          <span className="site-title-tagline">{profile.romanizedName} · 정보보안 연구 노트</span>
        </a>
        <nav aria-label="주요 메뉴" className="main-nav">
          <a href="/" aria-current={route.page === 'home' ? 'page' : undefined}>홈</a>
          <a href="/writeups/" aria-current={route.page === 'writeups' ? 'page' : undefined}>글</a>
          <a href="/about/" aria-current={route.page === 'about' ? 'page' : undefined}>About</a>
          <a href={profile.github} rel="noopener noreferrer" target="_blank">GitHub</a>
          <a href={`mailto:${profile.email}`}>연락</a>
        </nav>
      </div>
    </header>
  )
}

function PostSummary({ writeup }: { writeup: Writeup }) {
  return (
    <article className="post-summary">
      <h2 className="entry-title">
        <a href={`${writeupPath(writeup.slug)}/`}>{writeup.title}</a>
      </h2>
      <p className="entry-meta">
        <time dateTime={writeup.date}>{formatDate(writeup.date)}</time>
        <span aria-hidden="true"> · </span>
        <a href={categoryPath(writeup.category)}>{writeup.category}</a>
      </p>
      <p className="entry-summary">{writeup.summary}</p>
    </article>
  )
}

function HomePage() {
  return (
    <main id="main-content" className="content">
      <section className="intro" aria-label="소개">
        <img className="intro-photo" src="/profile.webp" alt={`${profile.name} 프로필 사진`} width={360} height={453} />
        <div>
          <h1 className="intro-name">{profile.name}</h1>
          <p className="intro-affiliation">{profile.affiliation}</p>
          <p className="intro-summary">정보보안 연구 · 취약점 분석 · CTF · AI 프로젝트</p>
        </div>
      </section>

      <h2 className="section-label">최근 글</h2>
      {sortedWriteups.slice(0, 6).map((writeup) => (
        <PostSummary key={writeup.slug} writeup={writeup} />
      ))}
      <p className="more-link"><a href="/writeups/">모든 글 보기 ({writeups.length}) →</a></p>
    </main>
  )
}

function WriteupsPage({ route }: { route: Route }) {
  const [query, setQuery] = useState('')
  const selectedWriteup = route.slug ? writeups.find((writeup) => writeup.slug === route.slug) : undefined

  const filteredWriteups = useMemo(() => {
    const normalizedQuery = query.trim().toLowerCase()
    return sortedWriteups.filter((writeup) => {
      if (route.category && writeup.category !== route.category) return false
      if (!normalizedQuery) return true
      return [writeup.title, writeup.summary, writeup.category, ...writeup.tags].join(' ').toLowerCase().includes(normalizedQuery)
    })
  }, [query, route.category])

  if (route.slug) {
    return selectedWriteup ? <ArticlePage writeup={selectedWriteup} /> : (
      <main id="main-content" className="content">
        <h1 className="page-title">글을 찾을 수 없습니다</h1>
        <p><a href="/writeups/">글 목록으로 돌아가기</a></p>
      </main>
    )
  }

  return (
    <main id="main-content" className="content">
      <h1 className="page-title">{route.category ? `카테고리: ${route.category}` : '글'}</h1>
      <p className="page-description">{writeupsDescription}</p>
      <label className="search-box">
        <span className="sr-only">글 검색</span>
        <input type="search" placeholder="제목 · 태그 검색" value={query} onChange={(event) => setQuery(event.target.value)} />
      </label>
      {route.category ? <p className="filter-note"><a href="/writeups/">← 전체 글 보기</a></p> : null}
      {filteredWriteups.map((writeup) => (
        <PostSummary key={writeup.slug} writeup={writeup} />
      ))}
      {filteredWriteups.length === 0 ? <p className="empty">조건에 맞는 글이 없습니다.</p> : null}
    </main>
  )
}

function ArticlePage({ writeup }: { writeup: Writeup }) {
  return (
    <main id="main-content" className="content">
      <article className="post">
        <header className="entry-header">
          <h1 className="entry-title">{writeup.title}</h1>
          <p className="entry-meta">
            <time dateTime={writeup.date}>{formatDate(writeup.date)}</time>
            <span aria-hidden="true"> · </span>
            <a href={categoryPath(writeup.category)}>{writeup.category}</a>
            <span aria-hidden="true"> · </span>
            {writeup.readTime}
          </p>
        </header>
        <p className="entry-lead">{writeup.summary}</p>
        <div className="markdown-body">
          <ReactMarkdown
            remarkPlugins={[remarkGfm]}
            components={{
              table: ({ children, ...props }) => (
                <div className="markdown-table-scroll" role="region" aria-label="본문 표 · 좌우 스크롤" tabIndex={0}>
                  <table {...props}>{children}</table>
                </div>
              ),
              a: ({ href, children, ...props }) => (
                <a href={href} rel="noopener noreferrer" target={href?.startsWith('http') ? '_blank' : undefined} {...props}>
                  {children}
                </a>
              ),
            }}
          >
            {writeup.content}
          </ReactMarkdown>
        </div>
        {writeup.tags.length ? (
          <p className="entry-tags">{writeup.tags.map((tag) => <span key={tag}>#{tag}</span>)}</p>
        ) : null}
      </article>
    </main>
  )
}

function Sidebar({ route }: { route: Route }) {
  const categoryCounts = WRITEUP_CATEGORIES.map((category) => ({
    category,
    count: writeups.filter((writeup) => writeup.category === category).length,
  })).filter(({ count }) => count > 0)

  return (
    <aside className="sidebar" aria-label="사이드바">
      <section className="widget">
        <h2 className="widget-title">카테고리</h2>
        <ul>
          {categoryCounts.map(({ category, count }) => (
            <li key={category}>
              <a href={categoryPath(category)} aria-current={route.category === category ? 'page' : undefined}>{category}</a>
              <span className="count">{count}</span>
            </li>
          ))}
        </ul>
      </section>

      <section className="widget">
        <h2 className="widget-title">최근 글</h2>
        <ul>
          {sortedWriteups.slice(0, 5).map((writeup) => (
            <li key={writeup.slug}><a href={`${writeupPath(writeup.slug)}/`}>{writeup.title}</a></li>
          ))}
        </ul>
      </section>

    </aside>
  )
}

function AboutPage() {
  return (
    <main id="main-content" className="content">
      <h1 className="page-title">About</h1>
      <p className="page-description">{profile.affiliation} {profile.name}의 수상, 취약점 제보, CTF, 경력 기록입니다.</p>
      {groupActivities().map((group) => (
        <section className="about-group" key={group.title}>
          <h2 className="about-group-title">{group.title}</h2>
          <ul className="about-list">
            {group.items.map((item) => (
              <li key={item.name}>
                <span className="about-item-name">{item.name}</span>
                {'displayDate' in item && item.displayDate ? <span className="about-item-date">{item.displayDate}</span> : null}
                {item.description && item.description !== item.name ? <span className="about-item-desc">{item.description}</span> : null}
              </li>
            ))}
          </ul>
        </section>
      ))}
      <section className="about-group">
        <h2 className="about-group-title">보도</h2>
        <ul className="about-list">
          {press.map((item) => (
            <li key={item.url}>
              <a className="about-item-name" href={item.url} rel="noopener noreferrer" target="_blank">{item.title}</a>
              <span className="about-item-date">{item.outlet} · {item.date.slice(0, 7).replace('-', '.')}</span>
            </li>
          ))}
        </ul>
      </section>
    </main>
  )
}

function Footer() {
  return (
    <footer className="site-footer">
      <div className="wrap">© 2026 {profile.name} · <a href="/">{profile.siteUrl.replace('https://', '')}</a></div>
    </footer>
  )
}

export default App
