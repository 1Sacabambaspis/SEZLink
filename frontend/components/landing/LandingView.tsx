"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { ArrowRight, ArrowUpRight, Menu, X } from "lucide-react";
import { MotionConfig, motion } from "motion/react";
import { cn } from "@/lib/utils";
import { apiFetch, formatNumber, formatRM } from "@/lib/api";
import type {
  ConsortiumPlan,
  CriterionResult,
  DimensionResult,
  MatchDetail,
  OpportunitySummary,
  ReadinessFinding,
  ReadinessPayload,
  SMESummary,
} from "@/lib/types";
import { CorridorLinks } from "@/components/landing/CorridorLinks";
import { STATUS_MEANING, StatusMark } from "@/components/signal/StatusMark";
import { Badge } from "@/components/signal/Badge";
import { Button } from "@/components/ui/button";

export interface ShowcaseData {
  synthetic: boolean;
  label: string;
  sme: SMESummary;
  readiness: {
    plain_summary?: string;
    scores: ReadinessPayload["scores"];
    band: ReadinessPayload["band"];
    dimensions: DimensionResult[];
    criteria: CriterionResult[];
    findings: ReadinessFinding[];
  };
  featured_opportunity: {
    opportunity: OpportunitySummary;
    match: MatchDetail;
  };
  closest_opportunity: {
    opportunity: OpportunitySummary;
    match: MatchDetail;
  } | null;
  all_opportunities?: OpportunitySummary[];
  consortium: {
    opportunity_id: number;
    opportunity_code: string;
    opportunity_title: string;
    required: number;
    unit: string;
    solver: string;
    plans: ConsortiumPlan[];
  };
}

/** One container and one vertical rhythm for every section of the page. */
const WRAP = "mx-auto w-full max-w-[1280px] px-5 sm:px-8";
const SECTION = "py-20 lg:py-28";

const EASE: [number, number, number, number] = [0.16, 1, 0.3, 1];
const stagger = { hidden: {}, shown: { transition: { staggerChildren: 0.08, delayChildren: 0.05 } } };
const rise = { hidden: { opacity: 0, y: 16 }, shown: { opacity: 1, y: 0, transition: { duration: 0.55, ease: EASE } } };

/** The seven things the platform does, in the order a business meets them. Each is a section of this page. */
const TOPICS = [
  { id: "profile", label: "Business profile", short: "Profile", title: "Put everything a buyer will ask for in one place.", line: "What you make, how much of it, and what proves it." },
  { id: "documents", label: "Documents & review", short: "Documents", title: "See what was read from each file, and confirm it.", line: "The file beside what was taken from it, page by page." },
  { id: "readiness", label: "Readiness assessment", short: "Readiness", title: "Get a score that separates what is proven from what is stated.", line: "Every requirement marked in one of five ways." },
  { id: "opportunities", label: "Opportunity discovery", short: "Opportunities", title: "Find tenders that fit, and see exactly why.", line: "Overall readiness and contract fit, kept apart." },
  { id: "partners", label: "Complementary partners", short: "Partners", title: "See which businesses hold what your bid lacks.", line: "Each unmet requirement with the businesses that can close it." },
  { id: "consortium", label: "Consortium planning", short: "Consortium", title: "Check whether a joint bid can deliver the order.", line: "Volume, cost and every mandatory rule, worked out by a solver." },
  { id: "recommendations", label: "Recommendations", short: "Recommendations", title: "Leave with a ranked list of what to do next.", line: "And a report you can hand to a buyer or a bank." },
];

const WORKSPACE_LINKS: Array<[string, string]> = [
  ["Overview", "/overview"],
  ["Business profile", "/business"],
  ["Documents & review", "/analysis"],
  ["Readiness report", "/readiness"],
  ["Opportunities", "/opportunities"],
  ["Partners & consortium", "/consortium"],
  ["Export report", "/reports"],
];

const PHOTO_CREDITS: Array<[string, string, string]> = [
  ["Port of Tanjung Pelepas container cranes (two photographs)", "Chareinity, Wikimedia Commons", "CC BY-SA 4.0"],
  ["Singapore and Johor Bahru at night, from the International Space Station", "NASA Johnson Space Center (iss073e0763866)", "Public domain"],
  ["Johor–Singapore Causeway and the Johor Bahru waterfront", "Lionel Lim, Wikimedia Commons", "CC BY 2.0"],
  ["An industrial complex in Johor, from the air", "Pangalau, Wikimedia Commons", "CC BY-SA 4.0"],
  ["Machining centres on a factory floor", "Marcin Wichary, Wikimedia Commons", "CC BY 2.0"],
];

/** Arrive once, when the block first comes into view. With reduced motion on, only the opacity changes. */
function Reveal({ children, className, delay = 0, rise = false }: { children: React.ReactNode; className?: string; delay?: number; rise?: boolean }) {
  return (
    <motion.div
      className={className}
      initial={{ opacity: 0, y: rise ? 28 : 0 }}
      whileInView={{ opacity: 1, y: 0 }}
      viewport={{ once: true, amount: 0.2 }}
      transition={{ duration: rise ? 0.7 : 0.5, delay, ease: EASE }}
    >
      {children}
    </motion.div>
  );
}

function Heading({ title, lead, dark = false, className }: { title: string; lead: string; dark?: boolean; className?: string }) {
  return (
    <Reveal className={cn("max-w-2xl", className)}>
      <h2 className={cn("font-display text-[1.75rem] leading-[1.12] font-semibold tracking-[-0.02em] sm:text-[2.125rem]", dark ? "text-white" : "text-ink")}>{title}</h2>
      <p className={cn("mt-4 text-base leading-relaxed sm:text-[17px]", dark ? "text-on-dark-2" : "text-ink-2")}>{lead}</p>
    </Reveal>
  );
}

/** A real capture of a workspace page, in a frame, with what it shows and the way in. */
function Shot({
  src,
  alt,
  width,
  height,
  href,
  label,
  caption,
  dark = false,
  className,
}: {
  src: string;
  alt: string;
  width: number;
  height: number;
  href: string;
  label: string;
  caption: string;
  dark?: boolean;
  className?: string;
}) {
  return (
    <div className={className}>
      <Link
        href={href}
        aria-label={`Open ${label}`}
        className="group block rounded-xl outline-none focus-visible:ring-2 focus-visible:ring-teal-500 focus-visible:ring-offset-2 focus-visible:ring-offset-canvas"
      >
        <span
          className={cn(
            "block overflow-hidden rounded-xl bg-surface transition-[box-shadow,transform] duration-300 ease-out group-hover:-translate-y-0.5",
            dark
              ? "shadow-[0_0_0_1px_rgba(255,255,255,0.16),var(--shadow-lg)] group-hover:shadow-[0_0_0_1px_rgba(255,255,255,0.22),var(--shadow-pop)]"
              : "shadow-[0_0_0_1px_var(--color-line-2),var(--shadow-md)] group-hover:shadow-[0_0_0_1px_var(--color-line-2),var(--shadow-pop)]",
          )}
        >
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img src={src} alt={alt} width={width} height={height} loading="lazy" decoding="async" className="block h-auto w-full" />
        </span>
      </Link>
      <div className="mt-3 flex flex-wrap items-baseline justify-between gap-x-5 gap-y-1">
        <p className={cn("min-w-0 flex-1 basis-64 text-[13px] leading-snug", dark ? "text-on-dark-3" : "text-ink-3")}>{caption}</p>
        <Link
          href={href}
          className={cn("inline-flex shrink-0 items-center gap-1 rounded-sm text-[13px] font-semibold outline-none focus-visible:ring-2 focus-visible:ring-teal-500", dark ? "text-teal-200 hover:text-white" : "text-teal-700 hover:text-teal-800")}
        >
          {label} <ArrowUpRight className="size-3.5" aria-hidden="true" />
        </Link>
      </div>
    </div>
  );
}

/** A titled row of two or three short points. Used in place of a row of cards. */
function Points({ items, dark = false }: { items: Array<[string, string]>; dark?: boolean }) {
  return (
    <dl className={cn("divide-y border-y", dark ? "divide-white/12 border-white/12" : "divide-line border-line")}>
      {items.map(([title, detail]) => (
        <div key={title} className="py-4 first:pt-0 last:pb-0">
          <dt className={cn("text-base font-semibold", dark ? "text-white" : "text-ink")}>{title}</dt>
          <dd className={cn("mt-1 text-sm leading-relaxed", dark ? "text-on-dark-2" : "text-ink-2")}>{detail}</dd>
        </div>
      ))}
    </dl>
  );
}

function Header() {
  const [open, setOpen] = useState(false);
  return (
    <header className="sticky top-0 z-40 border-b border-white/10 bg-navy-950/95 text-paper">
      <div className={cn(WRAP, "flex h-16 items-center justify-between gap-4")}>
        {/* The wordmark alone: with the seven topics and two actions, a tagline here pushes the last action past the content's edge */}
        <Link href="/" className="flex items-baseline rounded-sm outline-none focus-visible:ring-2 focus-visible:ring-teal-400" aria-label="SEZLink home">
          <span className="font-display text-[22px] font-bold tracking-[-0.02em] text-white">SEZLink</span>
        </Link>
        <nav aria-label="Product sections" className="hidden items-center lg:flex">
          {TOPICS.map((t, i) => (
            <a
              key={t.id}
              href={`#${t.id}`}
              className={cn("rounded-sm px-3 py-2 text-sm text-on-dark-2 transition-colors duration-150 hover:bg-white/[0.06] hover:text-white", i >= 5 && "hidden xl:inline-flex")}
            >
              {t.short}
            </a>
          ))}
        </nav>
        <div className="flex items-center gap-2">
          <Button variant="tertiary-on-dark" asChild className="hidden sm:inline-flex">
            <Link href="/login">Sign in</Link>
          </Button>
          <Button variant="on-dark" asChild>
            <Link href="/overview">
              Open the workspace <ArrowRight aria-hidden="true" />
            </Link>
          </Button>
          <button
            type="button"
            onClick={() => setOpen((v) => !v)}
            aria-expanded={open}
            aria-controls="landing-nav"
            aria-label={open ? "Close menu" : "Open menu"}
            className="inline-flex size-10 items-center justify-center rounded-md border border-white/20 text-paper transition-colors duration-150 hover:border-white/40 hover:bg-white/[0.12] lg:hidden"
          >
            {open ? <X className="size-5" aria-hidden="true" /> : <Menu className="size-5" aria-hidden="true" />}
          </button>
        </div>
      </div>
      {open && (
        <nav id="landing-nav" aria-label="Product sections" className="m-pop border-t border-white/10 bg-navy-950 lg:hidden">
          <div className={cn(WRAP, "flex flex-col py-2")}>
            {TOPICS.map((t) => (
              <a key={t.id} href={`#${t.id}`} onClick={() => setOpen(false)} className="rounded-sm px-2 py-3 text-base text-on-dark-2 hover:bg-white/[0.06] hover:text-white">
                {t.label}
              </a>
            ))}
            <Link href="/login" onClick={() => setOpen(false)} className="rounded-sm px-2 py-3 text-base font-semibold text-white hover:bg-white/[0.06]">
              Sign in
            </Link>
          </div>
        </nav>
      )}
    </header>
  );
}

function Hero({ data }: { data: ShowcaseData }) {
  const company = data.sme.company_name;
  const district = data.sme.district_name;
  return (
    <section className="hero-gradient relative isolate overflow-hidden text-paper" aria-label="What SEZLink does">
      {/* The graticule of a chart sheet, fading out from the illustration */}
      <div
        aria-hidden="true"
        className="pointer-events-none absolute inset-0 opacity-40 [background-image:linear-gradient(rgba(255,255,255,0.045)_1px,transparent_1px),linear-gradient(90deg,rgba(255,255,255,0.045)_1px,transparent_1px)] [background-size:88px_88px] [mask-image:radial-gradient(ellipse_at_72%_38%,black,transparent_72%)]"
      />
      <div className={cn(WRAP, "relative grid grid-cols-1 gap-12 pt-12 pb-16 lg:gap-14 lg:pt-14 lg:pb-20 xl:grid-cols-12 xl:items-center")}>
        <motion.div variants={stagger} initial="hidden" animate="shown" className="min-w-0 xl:col-span-5">
          {/* Not enlarged on wider windows: this column stays 474px, and a larger size strands "SME" on a line of its own */}
          <motion.h1 variants={rise} className="max-w-2xl font-display text-[2.5rem] leading-[1.04] font-bold tracking-[-0.028em] text-white sm:text-[3.25rem] lg:text-[3.5rem]">
            Connecting SME capabilities to industrial opportunities.
          </motion.h1>
          <motion.p variants={rise} className="mt-6 max-w-xl text-base leading-relaxed text-on-dark-2 sm:text-lg">
            SEZLink turns the certificates, machine lists and production records a factory already holds into a readiness profile a buyer can check. It then matches that profile against industrial tenders across Johor and lists, requirement by requirement, what still stands in the way.
          </motion.p>
          <motion.div variants={rise} className="mt-8 flex flex-col gap-3 sm:flex-row sm:flex-wrap sm:items-center">
            <Button size="lg" asChild className="w-full sm:w-auto">
              <Link href="/overview">
                Explore the platform <ArrowRight aria-hidden="true" />
              </Link>
            </Button>
            <Button size="lg" variant="on-dark" asChild className="w-full sm:w-auto">
              <a href="#how-it-works">Discover how it works</a>
            </Button>
          </motion.div>
          <motion.dl variants={rise} className="mt-10 grid max-w-xl gap-x-6 gap-y-5 border-t border-white/12 pt-6 sm:grid-cols-3">
            {[
              ["Backed by documents", "Every requirement points back to a page in a document."],
              ["Confirmed by people", "Nothing counts until someone confirms it."],
              ["Checked by a solver", "A joint bid is called feasible only when the calculation says so."],
            ].map(([title, detail]) => (
              <div key={title}>
                <dt className="text-sm font-semibold text-white">{title}</dt>
                <dd className="mt-1 text-[13px] leading-snug text-on-dark-2">{detail}</dd>
              </div>
            ))}
          </motion.dl>
        </motion.div>

        <motion.div initial={{ opacity: 0, y: 24 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.7, delay: 0.3, ease: EASE }} className="min-w-0 xl:col-span-7">
          <figure className="overflow-hidden rounded-xl shadow-[0_0_0_1px_rgba(255,255,255,0.14),var(--shadow-lg)]">
            <div className="relative aspect-[16/6.4] sm:aspect-[21/6] lg:aspect-[21/5] xl:aspect-[16/7]">
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img src="/images/hero-cranes.webp" alt="Rows of teal container cranes at the Port of Tanjung Pelepas, Johor" width={1800} height={1063} fetchPriority="high" className="absolute inset-0 h-full w-full object-cover object-[58%_42%]" />
              <p className="absolute top-3 right-3 hidden rounded-md bg-navy-950/85 px-3 py-1.5 text-xs text-paper sm:block">
                Port of Tanjung Pelepas, Johor. Photo: Chareinity, CC BY-SA 4.0
              </p>
            </div>
            <figcaption className="px-4 py-2.5 text-xs text-on-dark-3 sm:hidden">Port of Tanjung Pelepas, Johor. Photo: Chareinity, CC BY-SA 4.0</figcaption>
          </figure>
          <motion.div initial={{ opacity: 0, y: 24 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.7, delay: 0.5, ease: EASE }} className="relative z-10 mt-4 max-w-[780px] sm:-mt-16 sm:mr-10 lg:mr-28 xl:mr-10">
            <CorridorLinks opportunities={data.all_opportunities ?? []} homeDistrict={data.sme.district} />
            <p className="mt-2 flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
              <span className="text-xs text-on-dark-3">The corridor as SEZLink draws it, from the true positions of its districts.</span>
              <span className="text-xs text-on-dark-3">
                Shown for {company}, {district}: a synthetic demonstration business.
              </span>
            </p>
          </motion.div>
        </motion.div>
      </div>
    </section>
  );
}

/** The corridor at night, with the page's contents over it. */
function Contents() {
  return (
    <section id="how-it-works" className="relative isolate scroll-mt-16 overflow-hidden bg-navy-950 text-paper">
      {/* eslint-disable-next-line @next/next/no-img-element */}
      <img src="/images/corridor-night.webp" alt="" width={2000} height={1333} loading="lazy" decoding="async" className="absolute inset-0 h-full w-full object-cover object-[50%_46%]" />
      <div aria-hidden="true" className="absolute inset-0 bg-[linear-gradient(90deg,rgba(11,21,34,0.95)_0%,rgba(11,21,34,0.8)_44%,rgba(11,21,34,0.34)_100%)]" />
      <div className={cn(WRAP, SECTION, "relative grid gap-10 lg:grid-cols-12 lg:gap-14")}>
        <div className="lg:col-span-5">
          <Heading
            dark
            title="From a factory's own paperwork to a bid the business can stand behind."
            lead="Seven connected steps. Each one reuses what the one before it confirmed, so nothing is typed in twice and nothing is taken on trust."
          />
        </div>
        <Reveal className="lg:col-span-7">
          <ol className="grid gap-x-10 rounded-xl border border-white/10 bg-navy-950/55 p-4 backdrop-blur-sm sm:grid-cols-2 sm:p-6">
            {TOPICS.map((t, i) => (
              <li key={t.id} className={cn(i === 0 && "sm:col-span-2")}>
                <a href={`#${t.id}`} className="group flex h-full gap-4 rounded-lg px-3 py-4 transition-colors duration-150 hover:bg-white/[0.07]">
                  <span className="tnum font-mono text-sm text-teal-300" aria-hidden="true">
                    {i + 1}
                  </span>
                  <span className="min-w-0">
                    <span className="block font-display text-base font-semibold text-white">{t.title}</span>
                    <span className="mt-0.5 block text-sm leading-relaxed text-on-dark-3">{t.line}</span>
                  </span>
                  <ArrowRight className="mt-1 size-4 shrink-0 text-on-dark-4 transition-[transform,color] duration-150 group-hover:translate-x-0.5 group-hover:text-teal-200" aria-hidden="true" />
                </a>
              </li>
            ))}
          </ol>
        </Reveal>
      </div>
      <p className={cn(WRAP, "relative pb-5 text-xs text-on-dark-3 sm:text-right")}>Singapore (centre) and Johor Bahru (left) at night, photographed from the International Space Station. Photo: NASA, public domain.</p>
    </section>
  );
}

export function LandingView({ initial }: { initial: ShowcaseData }) {
  const [data, setData] = useState<ShowcaseData>(initial);

  // The page is written from a snapshot so it renders at once; the live figures replace it once the service answers.
  useEffect(() => {
    let current = true;
    apiFetch<ShowcaseData>("/public/showcase")
      .then((live) => {
        if (current && live?.sme?.code) setData(live);
      })
      .catch(() => {
        // The service is not answering: keep the snapshot.
      });
    return () => {
      current = false;
    };
  }, []);

  const sme = data.sme;
  // Every figure comes from the service, and the page has to stand even when the service sends one of them missing.
  const readiness = data.readiness;
  const opportunities = (data.all_opportunities ?? []).slice().sort((a, b) => (b.match?.fit ?? 0) - (a.match?.fit ?? 0));
  const plans = data.consortium?.plans ?? [];
  const plan = plans.find((p) => p.objective === "lowest_cost") ?? plans[0];
  const unit = (data.consortium?.unit || "units/month").replace("/", " per ");
  const findings = (readiness?.findings ?? []).slice().sort((a, b) => b.points - a.points || a.criterion_code.localeCompare(b.criterion_code));
  const requirements = readiness?.criteria?.length ?? 0;
  const dimensions = readiness?.dimensions?.length ?? 0;
  const score = readiness?.scores?.reported;

  return (
    <MotionConfig reducedMotion="user">
      <div className="min-h-screen bg-canvas text-ink">
        <Header />
        <main>
          <Hero data={data} />
          <Contents />

          {/* 1. The business profile: the page opposite a numbered account of what it holds */}
          <section id="profile" className="scroll-mt-16 bg-surface">
            <div className={cn(WRAP, SECTION, "grid gap-12 lg:grid-cols-12 lg:items-start lg:gap-14")}>
              <div className="lg:sticky lg:top-24 lg:col-span-5">
                <Heading title="Put everything a buyer will ask for in one place." lead="Record what you make, how much you can make each month, where you are, and which certificates and machines back it up. Save as you go. Where a value came from a confirmed document, the field says so." />
                <Reveal>
                  <ol className="mt-8 divide-y divide-line border-y border-line">
                    {[
                      ["Products and processes", "The product families you make and the work you do in-house."],
                      ["Capacity and cost", "How many units a month, and what each one costs you."],
                      ["Certifications", "The standards you hold, each one tied to its certificate."],
                      ["Business details", "District, registration, year established and headcount, ready to be filled from a document."],
                    ].map(([title, detail]) => (
                      <li key={title} className="py-4">
                        <h3 className="text-base font-semibold text-ink">{title}</h3>
                        <p className="mt-1 text-sm leading-relaxed text-ink-2">{detail}</p>
                      </li>
                    ))}
                  </ol>
                </Reveal>
                <Reveal>
                  <figure className="mt-8">
                    <div className="overflow-hidden rounded-lg border border-line">
                      {/* eslint-disable-next-line @next/next/no-img-element */}
                      <img src="/images/workshop-cnc.webp" alt="CNC machining centres along the aisle of a factory floor" width={1600} height={1614} loading="lazy" decoding="async" className="block aspect-[21/8] w-full object-cover object-[36%_42%]" />
                    </div>
                    <figcaption className="mt-2 text-xs text-ink-3">Machining centres on a factory floor. Photo: Marcin Wichary · CC BY 2.0</figcaption>
                  </figure>
                </Reveal>
                <Reveal className="mt-8">
                  <Button variant="secondary" asChild>
                    <Link href="/business">
                      Open the business profile <ArrowRight aria-hidden="true" />
                    </Link>
                  </Button>
                </Reveal>
              </div>
              <Reveal rise className="lg:col-span-7">
                <Shot
                  src="/images/product-profile.webp"
                  alt="The SEZLink business profile page: company details, production and pricing, and the business description, with four section tabs above."
                  width={2000}
                  height={1846}
                  href="/business"
                  label="Open this page"
                  caption="The business profile: company and location, production and pricing, capabilities and certifications, each in its own section."
                />
              </Reveal>
            </div>
          </section>

          {/* 2. Document review: a dark band with the workspace at reading size */}
          <section id="documents" className="panel-dark scroll-mt-16 text-paper">
            <div className={cn(WRAP, SECTION)}>
              <div className="grid gap-10 lg:grid-cols-12 lg:items-end lg:gap-14">
                <Heading
                  dark
                  className="lg:col-span-7"
                  title="Upload a certificate once. See exactly what was read, and where."
                  lead="SEZLink reads PDFs, Word files, spreadsheets and scans, then lays the file beside what it found. Each extracted item carries its page and the words it was read from, with a label saying whether it has been checked. You confirm what is right; nothing reaches your profile before that."
                />
                <Reveal className="lg:col-span-5">
                  <Points
                    dark
                    items={[
                      ["The source stays in view", "Pages or sheet rows on the left. Choose an item and its passage is marked on the page."],
                      ["Every reading is labelled", "Confirmed, awaiting your review, or not yet read: the label says which."],
                      ["You decide", "Tick what is correct and it is saved with its source. The rest stays out."],
                    ]}
                  />
                </Reveal>
              </div>
              <Reveal rise className="mt-12 lg:mt-14">
                <Shot
                  dark
                  src="/images/product-documents.webp"
                  alt="The SEZLink document review workspace with a maintenance schedule open: the reading steps, the document on the left and what was read from it on the right."
                  width={2000}
                  height={1402}
                  href="/analysis"
                  label="Open document review"
                  caption="Document review, with a maintenance schedule open. About three fifths of the width is the file; the rest is what was read from it."
                />
              </Reveal>
            </div>
          </section>

          {/* 3. Readiness: the report opposite the key to its marks */}
          <section id="readiness" className="scroll-mt-16 bg-canvas">
            <div className={cn(WRAP, SECTION, "grid gap-12 lg:grid-cols-12 lg:items-center lg:gap-14")}>
              <Reveal rise className="lg:col-span-7">
                <Shot
                  src="/images/product-readiness.webp"
                  alt="The SEZLink readiness report: the overall score and what backs it, the trend, the key to each mark, and how the score is worked out."
                  width={2000}
                  height={1402}
                  href="/readiness"
                  label="See the readiness report"
                  caption="The readiness report: the score, what backs it, and the key to every mark on the same screen."
                />
              </Reveal>
              <div className="lg:col-span-5">
                <Heading
                  title="Get a score that separates what is proven from what is stated."
                  lead={`The assessment covers ${requirements} requirements across ${dimensions} dimensions of your business, and each one is marked in one of five ways. Points backed by a confirmed document count in full. Points you have only stated yourself count for less until a document confirms them.`}
                />
                <Reveal className="mt-8 rounded-lg border border-line bg-surface p-5">
                  <p className="font-mono text-xs tracking-[0.06em] text-ink-3 uppercase">What each mark means</p>
                  <dl className="mt-3 space-y-3.5">
                    {STATUS_MEANING.map((item) => (
                      <div key={item.status}>
                        <dt>
                          <StatusMark status={item.status} label={item.label} />
                        </dt>
                        <dd className="mt-0.5 text-sm leading-relaxed text-ink-2">{item.meaning}</dd>
                      </div>
                    ))}
                  </dl>
                </Reveal>
                <Reveal className="mt-8">
                  <Button variant="secondary" asChild>
                    <Link href="/readiness">
                      See your readiness report <ArrowRight aria-hidden="true" />
                    </Link>
                  </Button>
                </Reveal>
              </div>
            </div>
          </section>

          {/* 4. Opportunities: the Causeway at night, with the workspace breaking out of the band */}
          <section id="opportunities" className="scroll-mt-16">
            <div className="relative isolate overflow-hidden bg-navy-950 text-paper">
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img src="/images/causeway-night.webp" alt="" width={2000} height={1301} loading="lazy" decoding="async" className="absolute inset-0 h-full w-full object-cover object-[50%_64%]" />
              <div aria-hidden="true" className="absolute inset-0 bg-[linear-gradient(90deg,rgba(11,21,34,0.94)_0%,rgba(11,21,34,0.72)_48%,rgba(11,21,34,0.26)_100%)]" />
              <div className={cn(WRAP, "pb-48 lg:pb-64")}>
              <div className="relative grid gap-10 pt-20 lg:grid-cols-12 lg:items-end lg:gap-14 lg:pt-28">
                <Heading
                  dark
                  className="lg:col-span-7"
                  title="Find tenders that fit, and see exactly why."
                  lead="Search industrial tenders by what you make and where you can deliver. SEZLink compares each one with your profile and lists the mandatory requirements you still have to meet, with the clause they come from."
                />
                <Reveal className="lg:col-span-5">
                  <div className="rounded-xl border border-white/10 bg-navy-950/60 p-5 backdrop-blur-sm">
                  <Points
                    dark
                    items={[
                      ["Readiness and fit are different numbers", "Your overall readiness sits beside each tender's own match, so you know which one decides the bid."],
                      ["Every requirement has its source", "The clause and page in the tender, beside how your business stands on it."],
                      ["Narrow it to what you can reach", "Search, industry and district filters, with the corridor map and the list working together."],
                    ]}
                  />
                  </div>
                </Reveal>
              </div>
              <p className="pt-6 text-right text-xs text-on-dark-3">The Johor–Singapore Causeway and the Johor Bahru waterfront. Photo: Lionel Lim · CC BY 2.0</p>
              </div>
            </div>
            <div className="bg-surface pb-20 lg:pb-28">
              <Reveal rise className={WRAP}>
                <div className="relative z-10 -mt-44 lg:-mt-56 lg:pr-14">
                  <Shot
                    src="/images/product-opportunities.webp"
                    alt="The SEZLink opportunities page: search, industry and district filters beside the corridor map, with the ranked list of tenders below."
                    width={2000}
                    height={1402}
                    href="/opportunities"
                    label="Browse opportunities"
                    caption="Opportunity discovery: the corridor map and filters above, tenders ranked by match below. Each one opens to its requirements."
                  />
                </div>
              </Reveal>
            </div>
          </section>

          {/* 5. Partners: the relationship map on the left, the account and a second view of the corridor on the right */}
          <section id="partners" className="scroll-mt-16 bg-canvas">
            <div className={cn(WRAP, SECTION, "grid gap-12 lg:grid-cols-12 lg:items-start lg:gap-14")}>
              <Reveal rise className="lg:col-span-7">
                <Shot
                  src="/images/product-partners.webp"
                  alt="The SEZLink partners page: your business's requirements down the middle, each with the businesses that can meet it, and a reading panel on the right."
                  width={2000}
                  height={1846}
                  href="/consortium"
                  label="Find complementary partners"
                  caption="Who complements you: each requirement your bid has not met, and the businesses whose confirmed records can."
                />
              </Reveal>
              <div className="lg:col-span-5">
                <Heading title="See which businesses hold what your bid lacks." lead="For every requirement you cannot meet, SEZLink lists other businesses on the corridor that can. Nothing is suggested: each one appears because a confirmed record says it holds the capability or the certificate." />
                <Reveal className="mt-8">
                  <Points
                    items={[
                      ["Who can close the gap", "Each unmet requirement with the businesses whose records satisfy it."],
                      ["What they bring", "The capability or certificate that qualifies them, and the capacity they have spare."],
                      ["Where they are", "Their district, so a joint bid stays workable."],
                    ]}
                  />
                </Reveal>
                <Reveal>
                  <figure className="mt-8">
                    <div className="overflow-hidden rounded-lg border border-line">
                      {/* eslint-disable-next-line @next/next/no-img-element */}
                      <img src="/images/aerial-industry.webp" alt="An industrial complex of tank farms and process units seen from the air" width={1600} height={1067} loading="lazy" decoding="async" className="block aspect-[3/2] w-full object-cover" />
                    </div>
                    <figcaption className="mt-2 text-xs text-ink-3">An industrial complex in Johor, from the air. Photo: Pangalau · CC BY-SA 4.0</figcaption>
                  </figure>
                </Reveal>
                <Reveal className="mt-8">
                  <Button variant="secondary" asChild>
                    <Link href="/consortium">
                      Find complementary partners <ArrowRight aria-hidden="true" />
                    </Link>
                  </Button>
                </Reveal>
              </div>
            </div>
          </section>

          {/* 6. Consortium feasibility: the solver's own figures first, then the planner */}
          <section id="consortium" className="scroll-mt-16 bg-surface">
            <div className={cn(WRAP, SECTION)}>
              <div className="grid gap-10 lg:grid-cols-12 lg:items-end lg:gap-14">
                <Heading
                  className="lg:col-span-8"
                  title="Check whether a joint bid can deliver the order."
                  lead="Choose the partners and the objective: lowest cost, extra headroom, or no single supplier above a set share. The solver works out how much each partner should supply. A plan is reported as feasible only when the volume is reached and every mandatory rule is satisfied. Anything still open is listed, not hidden."
                />
                <Reveal className="lg:col-span-4">
                  <div className="rounded-lg border border-line bg-canvas p-5">
                    {plan ? (
                      <>
                        <p className="text-[13px] text-ink-3">For tender {data.consortium.opportunity_code}, {plan.objective_label.toLowerCase()}.</p>
                        <p className="mt-2 flex flex-wrap items-center gap-2">
                          <Badge tone={plan.verdict === "complete" ? "success" : "warning"}>{plan.feasibility_label}</Badge>
                        </p>
                        <p className="mt-2 text-sm leading-relaxed text-ink-2">{plan.verdict_label || plan.plain_summary || plan.summary}</p>
                      </>
                    ) : (
                      <p className="text-sm leading-relaxed text-ink-2">The solver has not produced a plan for this tender, so there are no figures to show here.</p>
                    )}
                  </div>
                </Reveal>
              </div>
              {plan && (
                <Reveal className="mt-10 grid grid-cols-2 overflow-hidden rounded-lg border border-line bg-surface lg:grid-cols-4">
                  {[
                    ["Required by the tender", formatNumber(plan.required), unit],
                    ["Supplied by the group", formatNumber(plan.total_capacity), unit],
                    [`Available across ${plan.members.length} businesses`, formatNumber(plan.total_available ?? plan.members.reduce((sum, m) => sum + (m.available || 0), 0)), unit],
                    ["Estimated cost", formatRM(plan.estimated_cost), "per month"],
                  ].map(([label, figure, note], i) => (
                    <div key={label} className={cn("px-4 py-4 sm:px-5 sm:py-5", i % 2 === 1 && "border-l border-line", i >= 2 && "border-t border-line lg:border-t-0", i > 0 && "lg:border-l lg:border-line")}>
                      <p className="text-[13px] text-ink-3">{label}</p>
                      <p className="tnum mt-1.5 font-display text-[1.375rem] leading-none font-semibold tracking-[-0.02em] whitespace-nowrap text-ink sm:text-[1.75rem]">{figure}</p>
                      <p className="mt-1.5 font-mono text-xs text-ink-3">{note}</p>
                    </div>
                  ))}
                </Reveal>
              )}
              <Reveal rise className="mt-10 lg:pr-14">
                <Shot
                  src="/images/product-feasibility.webp"
                  alt="The SEZLink joint-bid planner: three plans to choose from, who supplies what in the plan, and the solver's rule check for it."
                  width={2000}
                  height={1402}
                  href="/consortium?plan=1"
                  label="Plan a joint bid"
                  caption="The joint-bid planner. The figure above is the solver's own result for the lowest-cost plan, not an estimate."
                />
              </Reveal>
            </div>
          </section>

          {/* 7. Recommendations and the report */}
          <section id="recommendations" className="scroll-mt-16 bg-canvas">
            <div className={cn(WRAP, SECTION, "grid gap-12 lg:grid-cols-12 lg:items-start lg:gap-14")}>
              <div className="lg:col-span-6">
                <Heading title="Leave with a ranked list of what to do next." lead="The report ranks the gaps that cost the most points and pairs each with the step that closes it. Share the result as a Word dossier or a printed PDF with a buyer, a bank or a partner." />
                <Reveal className="mt-8 overflow-hidden rounded-lg border border-line bg-surface">
                  <p className="border-b border-line px-5 py-3 text-[13px] text-ink-3">What to do next, for {sme.company_name}</p>
                  <ol className="divide-y divide-line">
                    {findings.slice(0, 4).map((f, i) => (
                      <li key={f.criterion_code} className="grid grid-cols-[1.5rem_1fr] gap-x-3 px-5 py-4">
                        <span className="tnum font-mono text-sm text-teal-700" aria-hidden="true">
                          {i + 1}
                        </span>
                        <div className="min-w-0">
                          <h3 className="text-base font-semibold text-ink">{f.criterion_name}</h3>
                          <p className="mt-1 text-sm leading-relaxed text-ink-2">{f.recommendation}</p>
                          <p className="mt-2">
                            <StatusMark status={f.status} label={f.status_label} size="xs" />
                            <span className="ml-3 font-mono text-xs text-ink-3">{f.action}</span>
                          </p>
                        </div>
                      </li>
                    ))}
                  </ol>
                </Reveal>
              </div>
              <Reveal rise className="lg:col-span-6 lg:mt-10">
                <Shot
                  src="/images/product-report.webp"
                  alt="The SEZLink export report: the readiness dossier with the score, the score by dimension, matched opportunities and the evidence register."
                  width={2000}
                  height={1678}
                  href="/reports"
                  label="Open the report"
                  caption="The export report: score, dimension by dimension, matched tenders, partner plans and the evidence register, ready to download."
                />
              </Reveal>
            </div>
          </section>

          <section className="relative isolate overflow-hidden bg-navy-950 text-paper" aria-label="Try the demonstration">
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img src="/images/ptp-wide.webp" alt="" width={2000} height={1333} loading="lazy" decoding="async" className="absolute inset-0 h-full w-full object-cover object-[50%_38%]" />
            <div aria-hidden="true" className="absolute inset-0 bg-[linear-gradient(180deg,rgba(11,21,34,0.94)_0%,rgba(11,21,34,0.8)_100%)] sm:bg-[linear-gradient(90deg,rgba(11,21,34,0.95)_0%,rgba(11,21,34,0.82)_42%,rgba(11,21,34,0.3)_100%)]" />
            <div className={cn(WRAP, "relative py-24 lg:py-32")}>
              <Reveal className="max-w-xl">
                <h2 className="font-display text-[2rem] leading-[1.08] font-semibold tracking-[-0.022em] text-white sm:text-[2.75rem]">Try it on a demonstration business.</h2>
                <p className="mt-5 text-base leading-relaxed text-on-dark-2 sm:text-lg">
                  Open the workspace as the owner of {sme.company_name}, a synthetic machining business in {sme.district_name}, with sample documents and {opportunities.length} tenders already loaded. Nothing to install and no account needed. Every figure on this page comes from it.
                </p>
                <div className="mt-8 flex flex-wrap items-center gap-3">
                  <Button size="lg" asChild>
                    <Link href="/overview">
                      Explore the platform <ArrowRight aria-hidden="true" />
                    </Link>
                  </Button>
                  <Button size="lg" variant="on-dark" asChild>
                    <Link href="/login">Sign in with a role</Link>
                  </Button>
                </div>
              </Reveal>
            </div>
            <p className={cn(WRAP, "absolute inset-x-0 bottom-4 text-xs text-on-dark-3")}>Port of Tanjung Pelepas, Johor. Photo: Chareinity · CC BY-SA 4.0</p>
          </section>
        </main>

        <footer className="border-t border-white/10 bg-navy-950 text-on-dark-2">
          <div className={cn(WRAP, "grid gap-10 py-14 sm:grid-cols-2 lg:grid-cols-12 lg:gap-14")}>
            <div className="sm:col-span-2 lg:col-span-5">
              <p className="font-display text-[22px] font-bold tracking-[-0.02em] text-white">SEZLink</p>
              <p className="mt-3 max-w-sm text-sm leading-relaxed text-on-dark-3">
                Readiness, document review, opportunity discovery and consortium planning for industrial businesses on the Johor–Singapore corridor.
              </p>
            </div>
            <nav aria-label="How it works" className="lg:col-span-4">
              <p className="text-xs font-semibold tracking-[0.04em] text-on-dark-4 uppercase">How it works</p>
              <ul className="mt-3 space-y-2.5">
                {TOPICS.map((t) => (
                  <li key={t.id}>
                    <a href={`#${t.id}`} className="text-sm text-on-dark-2 hover:text-white">
                      {t.title}
                    </a>
                  </li>
                ))}
              </ul>
            </nav>
            <nav aria-label="Workspace" className="lg:col-span-3">
              <p className="text-xs font-semibold tracking-[0.04em] text-on-dark-4 uppercase">Workspace</p>
              <ul className="mt-3 space-y-2.5">
                {WORKSPACE_LINKS.map(([label, href]) => (
                  <li key={href}>
                    <Link href={href} className="text-sm text-on-dark-2 hover:text-white">
                      {label}
                    </Link>
                  </li>
                ))}
                <li>
                  <Link href="/login" className="text-sm text-on-dark-2 hover:text-white">
                    Sign in
                  </Link>
                </li>
              </ul>
            </nav>
          </div>
          <div className="border-t border-white/10">
            <div className={cn(WRAP, "flex flex-col gap-4 py-5 text-xs text-on-dark-3 lg:flex-row lg:items-start lg:justify-between")}>
              <p className="max-w-xl leading-relaxed">
                {score != null ? `${score.toFixed(1)} readiness, ${opportunities.length} tenders` : `${opportunities.length} tenders`} and every other figure on this page were computed by SEZLink for a synthetic demonstration business. No real companies or tenders are shown. Documents in the workspace are supplied by its users.
              </p>
              <details className="max-w-xl rounded-md border border-white/10 px-3.5 py-2.5 lg:w-[27rem]">
                <summary className="cursor-pointer list-none rounded-sm text-xs text-on-dark-2 hover:text-paper [&::-webkit-details-marker]:hidden">
                  Photo credits and licences
                </summary>
                <ul className="mt-2.5 space-y-2 leading-relaxed">
                  {PHOTO_CREDITS.map(([work, author, licence]) => (
                    <li key={work}>
                      {work}. {author}. {licence}. Cropped or resized for this page; the full record is in <code className="font-mono text-on-dark-2">public/images/CREDITS.md</code>.
                    </li>
                  ))}
                </ul>
              </details>
            </div>
          </div>
        </footer>
      </div>
    </MotionConfig>
  );
}
