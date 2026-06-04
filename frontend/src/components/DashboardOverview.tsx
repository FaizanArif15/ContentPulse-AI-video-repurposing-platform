import {
  Activity,
  BarChart3,
  BriefcaseBusiness,
  Clapperboard,
  Music2,
  Sparkles,
  Video,
  type LucideIcon
} from "lucide-react";
import { stubbedDashboardStats } from "../lib/workspaceConfig";

type DashboardOverviewProps = {
  episodeCount: number;
};

type DashboardCardMeta = {
  description: string;
  Icon: LucideIcon;
  mark: string;
  tone: string;
};

const dashboardCardMeta: Record<string, DashboardCardMeta> = {
  tiktok: {
    description: "Short social cuts",
    Icon: Music2,
    mark: "TT",
    tone: "tiktok"
  },
  instagram_reels: {
    description: "Vertical reel picks",
    Icon: Video,
    mark: "IG",
    tone: "reels"
  },
  youtube_shorts: {
    description: "Shorts packages",
    Icon: Clapperboard,
    mark: "YT",
    tone: "youtube"
  },
  linkedin: {
    description: "Professional clips",
    Icon: BriefcaseBusiness,
    mark: "in",
    tone: "linkedin"
  },
  highlights: {
    description: "Long-form moments",
    Icon: Sparkles,
    mark: "HL",
    tone: "highlights"
  }
};

export function DashboardOverview({ episodeCount }: DashboardOverviewProps) {
  const totalOutputCount = stubbedDashboardStats.reduce((total, stat) => total + stat.value, 0);

  return (
    <section className="dashboard-overview dashboard-home" aria-label="Dashboard overview">
      <div className="dashboard-overview-head">
        <div>
          <span className="section-kicker">
            <Activity size={14} />
            Dashboard
          </span>
          <h2>All Episode Stats</h2>
        </div>
        <span className="dashboard-episode-pill">{episodeCount} episodes</span>
      </div>
      <article className="dashboard-total-card" aria-label="Dashboard totals">
        <div className="dashboard-total-main">
          <span className="dashboard-total-icon" aria-hidden="true">
            <BarChart3 size={24} />
          </span>
          <div className="dashboard-total-copy">
            <strong>{totalOutputCount.toLocaleString()}</strong>
            <span>Total outputs</span>
          </div>
        </div>
        <div className="dashboard-total-breakdown" aria-label="Platform output totals">
          {stubbedDashboardStats.map((stat) => (
            <span key={`${stat.key}-summary`}>
              <small>{stat.label}</small>
              <strong>{stat.value}</strong>
            </span>
          ))}
        </div>
      </article>
      <div className="dashboard-stat-grid">
        {stubbedDashboardStats.map((stat) => {
          const meta = dashboardCardMeta[stat.key] ?? dashboardCardMeta.highlights;
          const Icon = meta.Icon;

          return (
            <article className={`dashboard-stat-card platform-${meta.tone}`} key={stat.key}>
              <div className="dashboard-stat-card-top">
                <span className="dashboard-stat-icon" aria-hidden="true">
                  <Icon size={20} />
                  <span className="dashboard-platform-mark">{meta.mark}</span>
                </span>
                <div className="dashboard-stat-title">
                  <span>{stat.label}</span>
                  <small>{meta.description}</small>
                </div>
              </div>
              <div className="dashboard-stat-value">
                <strong>{stat.value}</strong>
                <span>Total outputs</span>
              </div>
            </article>
          );
        })}
      </div>
    </section>
  );
}
