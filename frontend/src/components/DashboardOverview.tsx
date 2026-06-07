import {
  Activity,
  BarChart3,
  BriefcaseBusiness,
  CheckCircle2,
  Clapperboard,
  Clock,
  Download,
  FileArchive,
  Music2,
  Sparkles,
  TrendingUp,
  Video,
  XCircle,
  type LucideIcon
} from "lucide-react";
import type { DashboardStats, PlatformStatusBreakdown } from "../types";

type DashboardOverviewProps = {
  episodeCount: number;
  stats: DashboardStats | null;
};

type PlatformMeta = {
  description: string;
  Icon: LucideIcon;
  mark: string;
  tone: string;
  label: string;
};

const platformMeta: Record<string, PlatformMeta> = {
  tiktok:          { label: "TikTok",         description: "Short social cuts",   Icon: Music2,            mark: "TT", tone: "tiktok"     },
  instagram_reels: { label: "Reels",           description: "Vertical reel picks", Icon: Video,             mark: "IG", tone: "reels"      },
  youtube_shorts:  { label: "YouTube Shorts",  description: "Shorts packages",     Icon: Clapperboard,      mark: "YT", tone: "youtube"    },
  linkedin:        { label: "LinkedIn",        description: "Professional clips",  Icon: BriefcaseBusiness, mark: "in", tone: "linkedin"   },
  highlights:      { label: "Highlights",      description: "Long-form moments",   Icon: Sparkles,          mark: "HL", tone: "highlights" }
};

const PLATFORM_KEYS = ["tiktok", "instagram_reels", "youtube_shorts", "linkedin", "highlights"] as const;

type KpiCardProps = {
  icon: React.ReactNode;
  value: number;
  label: string;
  variant?: "default" | "success" | "amber" | "slate";
};

function KpiCard({ icon, value, label, variant = "default" }: KpiCardProps) {
  return (
    <article className={`db-kpi-card db-kpi-${variant}`}>
      <span className="db-kpi-icon">{icon}</span>
      <div className="db-kpi-body">
        <strong className="db-kpi-value">{value.toLocaleString()}</strong>
        <span className="db-kpi-label">{label}</span>
      </div>
    </article>
  );
}

function ApprovalRing({ approved, total }: { approved: number; total: number }) {
  const pct = total > 0 ? Math.round((approved / total) * 100) : 0;
  const r = 16;
  const circ = 2 * Math.PI * r;
  const dash = (pct / 100) * circ;

  return (
    <div className="db-ring-wrap" title={`${pct}% approved`}>
      <svg width="42" height="42" viewBox="0 0 42 42" className="db-ring-svg">
        <circle cx="21" cy="21" r={r} className="db-ring-track" />
        <circle
          cx="21" cy="21" r={r}
          className="db-ring-fill"
          strokeDasharray={`${dash} ${circ - dash}`}
          strokeDashoffset={circ / 4}
        />
      </svg>
      <span className="db-ring-label">{pct}%</span>
    </div>
  );
}

function StatusPills({ ps }: { ps: PlatformStatusBreakdown }) {
  return (
    <div className="db-pc-pills">
      {ps.approved > 0 && (
        <span className="db-pill db-pill-approved">
          <CheckCircle2 size={10} /> {ps.approved}
        </span>
      )}
      {ps.recommended > 0 && (
        <span className="db-pill db-pill-pending">
          <Clock size={10} /> {ps.recommended}
        </span>
      )}
      {ps.rejected > 0 && (
        <span className="db-pill db-pill-rejected">
          <XCircle size={10} /> {ps.rejected}
        </span>
      )}
    </div>
  );
}

export function DashboardOverview({ episodeCount, stats }: DashboardOverviewProps) {
  const byPlatform    = stats?.clips_by_platform;
  const byStatus      = stats?.clips_by_status;
  const platformStatus = stats?.platform_status;
  const renders       = stats?.total_renders;

  const totalClips       = stats?.total_clips      ?? 0;
  const approvedClips    = stats?.approved_clips   ?? 0;
  const recommendedClips = byStatus?.recommended   ?? 0;
  const rejectedClips    = byStatus?.rejected      ?? 0;
  const approvalRate     = totalClips > 0 ? Math.round((approvedClips / totalClips) * 100) : 0;

  return (
    <section className="db-root" aria-label="Dashboard overview">

      {/* ── Hero banner ── */}
      <div className="db-hero">
        <div className="db-hero-orb db-hero-orb-1" aria-hidden="true" />
        <div className="db-hero-orb db-hero-orb-2" aria-hidden="true" />
        <div className="db-hero-orb db-hero-orb-3" aria-hidden="true" />

        <div className="db-hero-left">
          <span className="db-hero-eyebrow"><Activity size={13} /> Overview</span>
          <h2 className="db-hero-title">All Episode Stats</h2>
          <p className="db-hero-sub">Real-time clip performance across all platforms</p>
        </div>

        <div className="db-hero-right">
          <div className="db-hero-big-stat">
            <TrendingUp size={20} className="db-hero-trend-icon" />
            <span className="db-hero-big-num">{totalClips.toLocaleString()}</span>
            <span className="db-hero-big-label">total clips</span>
          </div>
          <div className="db-hero-meta-row">
            <span className="db-hero-pill">{episodeCount} episodes</span>
            <span className="db-hero-approval-pill">
              <CheckCircle2 size={12} />
              {approvalRate}% approved
            </span>
          </div>
        </div>
      </div>

      {/* ── KPI row ── */}
      <div className="db-kpi-row">
        <KpiCard icon={<BarChart3 size={17} />}    value={totalClips}               label="Total clips"    variant="default" />
        <KpiCard icon={<CheckCircle2 size={17} />} value={approvedClips}            label="Approved"       variant="success" />
        <KpiCard icon={<Activity size={17} />}     value={recommendedClips}         label="Pending review" variant="amber"   />
        <KpiCard icon={<Download size={17} />}     value={renders?.completed ?? 0}  label="Renders done"   variant="slate"   />
        <KpiCard icon={<FileArchive size={17} />}  value={stats?.total_exports ?? 0} label="Exports"       variant="slate"   />
      </div>

      {/* ── Platform cards ── */}
      <div className="db-platform-grid">
        {PLATFORM_KEYS.map((key) => {
          const meta  = platformMeta[key];
          const Icon  = meta.Icon;
          const count = byPlatform?.[key] ?? 0;
          const ps    = platformStatus?.[key] ?? { total: 0, approved: 0, recommended: 0, rejected: 0 };
          const approvedPct = count > 0 ? Math.round((ps.approved / count) * 100) : 0;

          return (
            <article className={`db-platform-card db-p-${meta.tone}`} key={key}>
              <div className="db-pc-mesh" aria-hidden="true" />

              <div className="db-pc-head">
                <div className="db-pc-icon-wrap">
                  <Icon size={22} />
                  <span className="db-pc-badge">{meta.mark}</span>
                </div>
                <div className="db-pc-meta">
                  <strong>{meta.label}</strong>
                  <small>{meta.description}</small>
                </div>
              </div>

              <div className="db-pc-center">
                <div className="db-pc-body">
                  <span className="db-pc-num">{count.toLocaleString()}</span>
                  <span className="db-pc-unit">clips</span>
                </div>
                {count > 0 && <ApprovalRing approved={ps.approved} total={count} />}
              </div>

              {/* approval bar: green=approved, amber=pending, red=rejected */}
              {count > 0 && (
                <div className="db-pc-bar-track">
                  {ps.approved > 0 && (
                    <div className="db-pc-bar-approved" style={{ width: `${(ps.approved / count) * 100}%` }}
                      title={`Approved: ${ps.approved}`} />
                  )}
                  {ps.recommended > 0 && (
                    <div className="db-pc-bar-pending" style={{ width: `${(ps.recommended / count) * 100}%` }}
                      title={`Pending: ${ps.recommended}`} />
                  )}
                  {ps.rejected > 0 && (
                    <div className="db-pc-bar-rejected" style={{ width: `${(ps.rejected / count) * 100}%` }}
                      title={`Rejected: ${ps.rejected}`} />
                  )}
                </div>
              )}

              <div className="db-pc-foot">
                <StatusPills ps={ps} />
                {count > 0 && (
                  <span className="db-pc-approval-rate">{approvedPct}% approved</span>
                )}
              </div>
            </article>
          );
        })}
      </div>

      {/* ── Status breakdown ── */}
      {totalClips > 0 && (
        <article className="db-status-card" aria-label="Clip status breakdown">
          <div className="db-status-head">
            <span className="db-status-title">Overall status breakdown</span>
            <div className="db-status-legend">
              <span className="db-dot db-dot-approved" /> Approved <strong>{approvedClips}</strong>
              <span className="db-dot db-dot-pending"  /> Pending  <strong>{recommendedClips}</strong>
              <span className="db-dot db-dot-rejected" /> Rejected <strong>{rejectedClips}</strong>
            </div>
          </div>
          <div className="db-status-track">
            {approvedClips > 0 && (
              <div className="db-status-seg db-seg-approved"
                style={{ width: `${(approvedClips / totalClips) * 100}%` }}
                title={`Approved: ${approvedClips}`} />
            )}
            {recommendedClips > 0 && (
              <div className="db-status-seg db-seg-pending"
                style={{ width: `${(recommendedClips / totalClips) * 100}%` }}
                title={`Pending: ${recommendedClips}`} />
            )}
            {rejectedClips > 0 && (
              <div className="db-status-seg db-seg-rejected"
                style={{ width: `${(rejectedClips / totalClips) * 100}%` }}
                title={`Rejected: ${rejectedClips}`} />
            )}
          </div>
        </article>
      )}

      {episodeCount === 0 && (
        <p className="db-empty-hint">Create your first episode in the sidebar to get started.</p>
      )}
    </section>
  );
}
