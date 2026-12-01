
import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import API from "../services/api";
import "./AdminDashboard.css";

function AdminDashboard() {
  const navigate = useNavigate();

  const [user, setUser] = useState(null);
  const [summary, setSummary] = useState(null);
  const [metrics, setMetrics] = useState(null);
  const [revenue, setRevenue] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    const loadDashboard = async () => {
      try {
        const userResponse = await API.get("/auth/me");

        if (userResponse.data.role !== "admin") {
          navigate("/dashboard");
          return;
        }

        setUser(userResponse.data);

        const [summaryResponse, metricsResponse, revenueResponse] =
          await Promise.all([
            API.get("/dashboard/summary"),
            API.get("/dashboard/subscription-metrics"),
            API.get("/dashboard/revenue-by-plan"),
          ]);

        setSummary(summaryResponse.data);
        setMetrics(metricsResponse.data);
        setRevenue(revenueResponse.data);
      } catch (err) {
        if (err.response?.status === 401) {
          localStorage.removeItem("access_token");
          navigate("/login");
          return;
        }

        setError(
          err.response?.data?.detail || "Unable to load admin dashboard."
        );
      } finally {
        setLoading(false);
      }
    };

    loadDashboard();
  }, [navigate]);

  const handleLogout = () => {
    localStorage.removeItem("access_token");
    navigate("/login");
  };

  const formatCurrency = (amount) =>
    new Intl.NumberFormat("en-IN", {
      style: "currency",
      currency: "INR",
      maximumFractionDigits: 2,
    }).format(amount || 0);

  if (loading) {
    return <div className="admin-loading">Loading Admin Dashboard...</div>;
  }

  if (error) {
    return <div className="admin-error">{error}</div>;
  }

  if (!summary || !metrics) {
    return <div className="admin-error">Dashboard data unavailable.</div>;
  }

  const statusItems = [
    { name: "Active", value: metrics.active || 0, color: "#2563eb" },
    { name: "Trial", value: metrics.trial || 0, color: "#8b5cf6" },
    { name: "Past Due", value: metrics.past_due || 0, color: "#f59e0b" },
    { name: "Cancelled", value: metrics.cancelled || 0, color: "#ef4444" },
  ];

  const totalStatus = statusItems.reduce(
    (total, item) => total + item.value,
    0
  );

  const maxRevenue = Math.max(
    ...revenue.map((item) => Number(item.revenue)),
    1
  );

  return (
    <div className="admin-layout">
      <aside className="admin-sidebar">
        <div className="admin-brand">
          <div className="admin-brand-icon">S</div>
          <div>
            <h2>Subscript</h2>
            <span>ADMIN WORKSPACE</span>
          </div>
        </div>

        <div className="admin-nav-heading">MANAGEMENT</div>

        <div className="admin-nav-item active">
          <span>▦</span> Dashboard
        </div>

        <div className="admin-nav-item">
          <span>◷</span> Subscription Analytics
        </div>

        <div className="admin-nav-item">
          <span>₹</span> Revenue Overview
        </div>

        <div className="admin-sidebar-bottom">
          <div className="admin-profile">
            <div className="admin-avatar">
              {user?.name?.charAt(0)?.toUpperCase() || "A"}
            </div>
            <div className="admin-profile-info">
              <strong>{user?.name || "Administrator"}</strong>
              <span>Administrator</span>
            </div>
          </div>

          <button className="admin-logout" onClick={handleLogout}>
            ↪ Sign Out
          </button>
        </div>
      </aside>

      <main className="admin-main">
        <header className="admin-topbar">
          <div>
            <span className="admin-breadcrumb">WORKSPACE / OVERVIEW</span>
            <h1>Admin Dashboard</h1>
          </div>

          <div className="admin-top-user">
            <span className="admin-status-dot"></span>
            System Overview
          </div>
        </header>

        <section className="admin-welcome">
          <div>
            <span className="admin-eyebrow">BUSINESS INTELLIGENCE</span>
            <h2>Welcome back, {user?.name?.split(" ")[0] || "Admin"}!</h2>
            <p>Here's how your subscription business is performing.</p>
          </div>
          <div className="admin-welcome-icon">✦</div>
        </section>

        <section className="admin-section">
          <div className="admin-section-heading">
            <div>
              <h2>Business Overview</h2>
              <p>Key performance indicators</p>
            </div>
          </div>

          <div className="admin-stats-grid">
            <div className="admin-stat-card">
              <div className="admin-stat-top">
                <span>Total Customers</span>
                <div className="admin-stat-icon blue">♙</div>
              </div>
              <strong>{summary.total_customers}</strong>
              <small>Registered customers</small>
            </div>

            <div className="admin-stat-card">
              <div className="admin-stat-top">
                <span>Active Subscriptions</span>
                <div className="admin-stat-icon green">✓</div>
              </div>
              <strong>{summary.active_subscriptions}</strong>
              <small>Currently active</small>
            </div>

            <div className="admin-stat-card">
              <div className="admin-stat-top">
                <span>Monthly Recurring Revenue</span>
                <div className="admin-stat-icon purple">₹</div>
              </div>
              <strong>{formatCurrency(summary.mrr)}</strong>
              <small>Normalized monthly revenue</small>
            </div>

            <div className="admin-stat-card">
              <div className="admin-stat-top">
                <span>Cancelled Subscriptions</span>
                <div className="admin-stat-icon red">↘</div>
              </div>
              <strong>{summary.cancelled_subscriptions}</strong>
              <small>Cancelled subscriptions</small>
            </div>
          </div>
        </section>

        <section className="admin-rate-grid">
          <div className="admin-rate-card">
            <div className="admin-rate-heading">
              <span>Churn Rate</span>
              <span className="admin-rate-symbol red-text">↘</span>
            </div>
            <strong>{summary.churn_rate}%</strong>
            <div className="admin-progress-track">
              <div
                className="admin-progress-fill red-fill"
                style={{
                  width: `${Math.min(Number(summary.churn_rate) || 0, 100)}%`,
                }}
              ></div>
            </div>
            <small>Cancelled / Total subscriptions</small>
          </div>

          <div className="admin-rate-card">
            <div className="admin-rate-heading">
              <span>Trial Conversion Rate</span>
              <span className="admin-rate-symbol green-text">↗</span>
            </div>
            <strong>{summary.trial_conversion_rate}%</strong>
            <div className="admin-progress-track">
              <div
                className="admin-progress-fill green-fill"
                style={{
                  width: `${Math.min(
                    Number(summary.trial_conversion_rate) || 0,
                    100
                  )}%`,
                }}
              ></div>
            </div>
            <small>Trials converted into active subscriptions</small>
          </div>
        </section>

        <section className="admin-analytics-grid">
          <div className="admin-panel">
            <div className="admin-panel-heading">
              <div>
                <h2>Revenue by Plan</h2>
                <p>Monthly recurring revenue contribution</p>
              </div>
              <span className="admin-panel-icon">₹</span>
            </div>

            {revenue.length === 0 ? (
              <p className="admin-empty">No revenue data available.</p>
            ) : (
              <div className="admin-revenue-list">
                {revenue.map((item) => (
                  <div className="admin-revenue-item" key={item.plan}>
                    <div className="admin-revenue-label">
                      <strong>{item.plan}</strong>
                      <span>{formatCurrency(item.revenue)}</span>
                    </div>
                    <div className="admin-bar-track">
                      <div
                        className="admin-bar-fill"
                        style={{
                          width: `${
                            (Number(item.revenue) / maxRevenue) * 100
                          }%`,
                        }}
                      ></div>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>

          <div className="admin-panel">
            <div className="admin-panel-heading">
              <div>
                <h2>Subscription Metrics</h2>
                <p>Current subscription distribution</p>
              </div>
              <span className="admin-panel-icon">◉</span>
            </div>

            <div className="admin-total-subscriptions">
              <strong>{metrics.total_subscriptions ?? totalStatus}</strong>
              <span>Total subscriptions</span>
            </div>

            <div className="admin-status-list">
              {statusItems.map((item) => (
                <div className="admin-status-item" key={item.name}>
                  <div className="admin-status-label">
                    <span
                      className="admin-status-dot"
                      style={{ background: item.color }}
                    ></span>
                    <span>{item.name}</span>
                  </div>
                  <strong>{item.value}</strong>
                </div>
              ))}
            </div>

            <div className="admin-status-track">
              {statusItems.map((item) => (
                <div
                  key={item.name}
                  style={{
                    width: `${
                      totalStatus ? (item.value / totalStatus) * 100 : 0
                    }%`,
                    background: item.color,
                  }}
                ></div>
              ))}
            </div>
          </div>
        </section>

        <footer className="admin-footer">
          Subscription Billing Platform · Admin Analytics
        </footer>
      </main>
    </div>
  );
}

export default AdminDashboard;
