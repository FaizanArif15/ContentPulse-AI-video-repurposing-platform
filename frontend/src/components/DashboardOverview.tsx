import { Activity, Layers3 } from "lucide-react";
import { stubbedDashboardStats } from "../lib/workspaceConfig";

type DashboardOverviewProps = {
  episodeCount: number;
};

export function DashboardOverview({ episodeCount }: DashboardOverviewProps) {
  return (
    <section className="dashboard-overview dashboard-home" aria-label="Dashboard overview">
      <div className="dashboard-overview-head">
        <div>
          <span className="section-kicker">
            <Activity size={14} />
            Dashboard
          </span>
          <h2>All episode stats</h2>
        </div>
        <small>{episodeCount} episodes created</small>
      </div>
      <div className="dashboard-stat-grid">
        {stubbedDashboardStats.map((stat) => (
          <article className="dashboard-stat-card" key={stat.key}>
            <div className="dashboard-stat-title">
              <span className="dashboard-stat-icon">
                <Layers3 size={15} />
              </span>
              <span>{stat.label}</span>
            </div>
            <strong>{stat.value}</strong>
            <small>Total outputs</small>
          </article>
        ))}
      </div>
    </section>
  );
}
