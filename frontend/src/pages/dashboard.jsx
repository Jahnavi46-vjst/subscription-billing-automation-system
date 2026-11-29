
import { useCallback, useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { jsPDF } from "jspdf";
import API from "../services/api";
import "./dashboard.css";

function Dashboard() {
  const navigate = useNavigate();

  // =========================
  // STATE
  // =========================

  const [user, setUser] = useState(null);

  const [invoices, setInvoices] = useState([]);
  const [payments, setPayments] = useState([]);
  const [refunds, setRefunds] = useState([]);
  const [subscriptions, setSubscriptions] = useState([]);
const [subscriptionsLoading, setSubscriptionsLoading] = useState(false);
const [subscriptionsError, setSubscriptionsError] = useState("");

  const [loading, setLoading] = useState(false);
  const [paymentsLoading, setPaymentsLoading] = useState(false);
  const [refundsLoading, setRefundsLoading] = useState(false);

  const [error, setError] = useState("");
  const [paymentsError, setPaymentsError] = useState("");
  const [refundsError, setRefundsError] = useState("");

  const [invoiceNumber, setInvoiceNumber] = useState("");
  const [invoiceDate, setInvoiceDate] = useState("");
  const [status, setStatus] = useState("");

  const [selectedInvoice, setSelectedInvoice] = useState(null);
  const [selectedPayment, setSelectedPayment] = useState(null);
  const [selectedRefund, setSelectedRefund] = useState(null);
  const [paymentActionLoading, setPaymentActionLoading] = useState(false);
  const [refundActionLoading, setRefundActionLoading] = useState(false);
  const [activeSection, setActiveSection] = useState("dashboard");

  // =========================
  // AUTHENTICATION
  // =========================

  const getAuthHeaders = () => ({
    Authorization: `Bearer ${localStorage.getItem("access_token")}`,
  });

  // =========================
  // FETCH INVOICES
  // =========================

  const fetchInvoices = useCallback(async (filters = {}) => {
    setLoading(true);
    setError("");

    try {
      const response = await API.get("/invoices", {
        headers: getAuthHeaders(),
        params: filters,
      });

      setInvoices(
        Array.isArray(response.data) ? response.data : []
      );
    } catch (err) {
      setError(
        err.response?.data?.detail || "Unable to load invoices."
      );
    } finally {
      setLoading(false);
    }
  }, []);

  // =========================
  // FETCH PAYMENTS
  // =========================

  const fetchPayments = useCallback(async () => {
    setPaymentsLoading(true);
    setPaymentsError("");

    try {
      const response = await API.get("/payments", {
        headers: getAuthHeaders(),
      });

      setPayments(
        Array.isArray(response.data)
          ? response.data
          : response.data?.payments || []
      );
    } catch (err) {
      setPaymentsError(
        err.response?.data?.detail || "Unable to load payments."
      );
    } finally {
      setPaymentsLoading(false);
    }
  }, []);

  // =========================
  // FETCH REFUNDS
  // =========================

  const fetchRefunds = useCallback(async () => {
    setRefundsLoading(true);
    setRefundsError("");

    try {
      const response = await API.get("/refunds", {
        headers: getAuthHeaders(),
      });

      setRefunds(
        Array.isArray(response.data)
          ? response.data
          : response.data?.refunds || []
      );
    } catch (err) {
      setRefundsError(
        err.response?.data?.detail || "Unable to load refunds."
      );
    } finally {
      setRefundsLoading(false);
    }
  }, []);

    // =========================
  // FETCH CUSTOMER SUBSCRIPTIONS
  // =========================

  const fetchSubscriptions = useCallback(async () => {
    setSubscriptionsLoading(true);
    setSubscriptionsError("");

    try {
      const response = await API.get("/subscriptions", {
        headers: getAuthHeaders(),
      });

      setSubscriptions(
        Array.isArray(response.data) ? response.data : []
      );
    } catch (err) {
      setSubscriptionsError(
        err.response?.data?.detail ||
        "Unable to load subscriptions."
      );
    } finally {
      setSubscriptionsLoading(false);
    }
  }, []);

  
  // =========================
  // DASHBOARD INITIALIZATION
  // =========================

  useEffect(() => {
    const fetchDashboard = async () => {
      const token = localStorage.getItem("access_token");

      if (!token) {
        navigate("/login");
        return;
      }

      try {
        const response = await API.get("/auth/me", {
          headers: getAuthHeaders(),
        });

        setUser(response.data);
      } catch (err) {
        console.error("Authentication error:", err);
        console.error("Response:", err.response?.data);
        console.error("Status:", err.response?.status);

        if (err.response?.status === 401) {
          localStorage.removeItem("access_token");
          navigate("/login");
          return;
        }

        alert(
          `Unable to verify login: ${
            err.response?.data?.detail || err.message
          }`
        );
        return;
      }

      // Load dashboard data separately
      await Promise.all([
        fetchInvoices(),
        fetchPayments(),
        fetchRefunds(),
        fetchSubscriptions(),
      ]);
    };

    fetchDashboard();
    }, [
    navigate,
    fetchInvoices,
    fetchPayments,
    fetchRefunds,
    fetchSubscriptions,
  ]);


  // =========================
  // INVOICE SEARCH
  // =========================

  const handleSearch = () => {
    const filters = {};

    if (invoiceNumber.trim()) {
      filters.invoice_number = invoiceNumber.trim();
    }

    if (invoiceDate) {
      filters.invoice_date = invoiceDate;
    }

    if (status) {
      filters.status = status;
    }

    fetchInvoices(filters);
  };

  const clearFilters = () => {
    setInvoiceNumber("");
    setInvoiceDate("");
    setStatus("");
    fetchInvoices();
  };

  // =========================
  // VIEW INVOICE
  // =========================

  const viewInvoice = async (id) => {
    setError("");

    try {
      const response = await API.get(`/invoices/${id}`, {
        headers: getAuthHeaders(),
      });

      setSelectedInvoice(response.data);
    } catch (err) {
      setError(
        err.response?.data?.detail ||
        "Unable to load invoice details."
      );
    }
  };

  // =========================
  // VIEW PAYMENT
  // =========================

  const viewPayment = async (id) => {
    setPaymentsError("");

    try {
      const response = await API.get(`/payments/${id}`, {
        headers: getAuthHeaders(),
      });

      setSelectedPayment(response.data);
    } catch (err) {
      setPaymentsError(
        err.response?.data?.detail ||
        "Unable to load payment details."
      );
    }
  };

  // =========================
  // VIEW REFUND
  // =========================

  const viewRefund = async (id) => {
    setRefundsError("");

    try {
      const response = await API.get(`/refunds/${id}`, {
        headers: getAuthHeaders(),
      });

      setSelectedRefund(response.data);
    } catch (err) {
      setRefundsError(
        err.response?.data?.detail ||
        "Unable to load refund details."
      );
    }
  };
  // =========================
  // GENERATE GST INVOICE
  // =========================

  const generateInvoice = async (subscriptionId) => {
    try {
      const response = await API.post(
        "/invoices/generate",
        {
          subscription_id: subscriptionId,
          tax_rate_percent: 18,
        },
        {
          headers: getAuthHeaders(),
        }
      );

      const invoice = response.data;

      alert(
        `Invoice generated successfully!\n\n` +
        `Invoice: ${invoice.invoice_number}\n` +
        `Base Price: Rs. ${Number(invoice.subtotal).toFixed(2)}\n` +
        `GST (18%): Rs. ${Number(invoice.tax_amount).toFixed(2)}\n` +
        `Total: Rs. ${(
          Number(invoice.subtotal) +
          Number(invoice.tax_amount)
        ).toFixed(2)}`
      );

      await fetchInvoices();
    } catch (err) {
      alert(
        err.response?.data?.detail ||
        "Unable to generate invoice."
      );
    }
  };

// =========================
// PROCESS / RETRY PAYMENT
// =========================

const processPayment = async (invoiceId, paymentMethod = "mock_gateway") => {
  if (paymentActionLoading) return;

  setPaymentActionLoading(true);
  setPaymentsError("");

  try {
    const response = await API.post(
      "/payments/process",
      {
        invoice_id: invoiceId,
        payment_method: paymentMethod,
      },
      {
        headers: getAuthHeaders(),
      }
    );

    alert(
      response.data.status === "success"
        ? "Payment successful!"
        : "Payment failed. Please check the retry schedule."
    );

    await Promise.all([
      fetchInvoices(),
      fetchPayments(),
      fetchRefunds(),
    ]);
  } catch (err) {
    alert(
      err.response?.data?.detail ||
      "Unable to process payment."
    );
  } finally {
    setPaymentActionLoading(false);
  }
};

// =========================
// CALCULATE AND PROCESS REFUND
// =========================

const processRefund = async (invoiceId) => {
  try {
    const calculation = await API.get(
      `/refunds/calculate/${invoiceId}`,
      { headers: getAuthHeaders() }
    );

    const amount = calculation.data.refundable_amount;

    if (Number(amount) <= 0) {
      alert("No refundable amount is available.");
      return;
    }

    const confirmed = window.confirm(
      `Eligible refund: ${formatCurrency(amount)}\n\nProceed with refund?`
    );

    if (!confirmed) return;

    const reason = window.prompt(
      "Enter refund reason:",
      "Subscription cancellation"
    );

    if (reason === null) return;

    const response = await API.post(
      "/refunds/process",
      null,
      {
        params: { invoice_id: invoiceId, reason },
        headers: getAuthHeaders(),
      }
    );

    alert(response.data.message || "Refund processed successfully!");

    await Promise.all([
      fetchRefunds(),
      fetchPayments(),
      fetchInvoices(),
    ]);
  } catch (err) {
    alert(
      err.response?.data?.detail ||
      "Unable to calculate or process refund."
    );
  }
};

  // =========================
  // DOWNLOAD INVOICE PDF
  // =========================

  const downloadPDF = (invoice) => {
    const doc = new jsPDF();
    const left = 20;
    let y = 25;

    doc.setFontSize(20);
    doc.text("SUBSCRIPTION BILLING SYSTEM", left, y);

    y += 15;

    doc.setFontSize(16);
    doc.text("INVOICE", left, y);

    y += 12;

    doc.setFontSize(11);

    const lines = [
      `Invoice Number: ${invoice.invoice_number}`,
      `Invoice Date: ${new Date(invoice.invoice_date).toLocaleString()}`,
      `Due Date: ${new Date(invoice.due_date).toLocaleString()}`,
      `Payment Status: ${invoice.status?.toUpperCase() || "N/A"}`,
      "",
      "CUSTOMER DETAILS",
      `Name: ${invoice.customer_name || "N/A"}`,
      `Email: ${invoice.customer_email || "N/A"}`,
      `Phone: ${invoice.customer_phone || "N/A"}`,
      "",
      "PLAN DETAILS",
      `Plan: ${invoice.plan_name || "N/A"}`,
      `Billing Interval: ${invoice.plan_billing_interval || "N/A"}`,
      "",
      `Base Price: Rs. ${Number(invoice.subtotal || 0).toFixed(2)}`,
      `GST (18%): Rs. ${Number(invoice.tax_amount || 0).toFixed(2)}`,
      `Total Before Credits: Rs. ${(Number(invoice.subtotal || 0) + Number(invoice.tax_amount || 0)).toFixed(2)}`,
      `Credit Applied: Rs. ${Number(invoice.credit_applied || 0).toFixed(2)}`,
      `Final Amount Due: Rs. ${Number(invoice.total_amount || 0).toFixed(2)}`,
      "",
      "Thank you for your business!",
    ];

    lines.forEach((line) => {
      if (y > 275) {
        doc.addPage();
        y = 20;
      }

      doc.text(line, left, y);
      y += 9;
    });

    doc.save(`${invoice.invoice_number}.pdf`);
  };

  // =========================
  // LOGOUT
  // =========================

  const handleLogout = () => {
    localStorage.removeItem("access_token");
    navigate("/login");
  };

  // =========================
  // NAVIGATION
  // =========================

  const scrollToSection = (sectionId) => {
    setActiveSection(sectionId);

    document.getElementById(sectionId)?.scrollIntoView({
      behavior: "smooth",
      block: "start",
    });
  };

  // =========================
  // LOADING
  // =========================

  if (!user) {
    return (
      <div className="dashboard-loading">
        Loading dashboard...
      </div>
    );
  }

  // =========================
  // CALCULATIONS
  // =========================

  const paidInvoices = invoices.filter(
    (invoice) => invoice.status?.toLowerCase() === "paid"
  );

  const pendingInvoices = invoices.filter(
    (invoice) => invoice.status?.toLowerCase() === "unpaid"
  );

  const totalAmount = invoices.reduce(
    (sum, invoice) =>
      sum + Number(invoice.total_amount || 0),
    0
  );

  const paidAmount = paidInvoices.reduce(
    (sum, invoice) =>
      sum + Number(invoice.total_amount || 0),
    0
  );

  const pendingAmount = pendingInvoices.reduce(
    (sum, invoice) =>
      sum + Number(invoice.total_amount || 0),
    0
  );

  const successfulPayments = payments.filter(
    (payment) => payment.status?.toLowerCase() === "success"
  );

  const failedPayments = payments.filter(
    (payment) => payment.status?.toLowerCase() === "failed"
  );

  const totalRefundAmount = refunds.reduce(
    (sum, refund) =>
      sum + Number(refund.amount || 0),
    0
  );

  const formatCurrency = (amount) =>
    `₹${Number(amount || 0).toLocaleString("en-IN", {
      minimumFractionDigits: 2,
      maximumFractionDigits: 2,
    })}`;

  // =========================
  // SIDEBAR NAVIGATION ITEMS
  // =========================

  const navItems = [
  { id: "dashboard", icon: "⌂", label: "Dashboard" },
  { id: "subscriptions", icon: "↻", label: "My Subscriptions" },
  { id: "invoices", icon: "▤", label: "My Invoices" },
  { id: "payments", icon: "₹", label: "My Payments" },
  { id: "refunds", icon: "↩", label: "My Refunds" },
];

  // =========================
  // UI
  // =========================

  return (
    <div className="app-layout">

      {/* SIDEBAR */}

      <aside className="sidebar">

        <div className="brand">
          <div className="brand-icon">S</div>

          <div>
            <h2>Subscript</h2>
            <span>Billing Platform</span>
          </div>
        </div>

        <p className="nav-heading">WORKSPACE</p>

        <nav className="side-navigation">
          {navItems.map((item) => (
            <button
              key={item.id}
              className={`nav-link ${
                activeSection === item.id ? "active" : ""
              }`}
              onClick={() => scrollToSection(item.id)}
            >
              <span className="nav-icon">{item.icon}</span>
              {item.label}
            </button>
          ))}
        </nav>

        <div className="sidebar-bottom">

          <div className="help-card">
            <div className="help-icon">✦</div>
            <h4>Need assistance?</h4>
            <p>
              Manage your billing information with ease.
            </p>
          </div>

          <button
            className="logout-button"
            onClick={handleLogout}
          >
            <span>↪</span> Sign Out
          </button>

        </div>
      </aside>

      {/* MAIN CONTENT */}

      <main className="main-area">

        {/* TOP BAR */}

        <header className="topbar">

          <div>
            <span className="topbar-label">
              WORKSPACE / OVERVIEW
            </span>

            <h2>Subscription Dashboard</h2>
          </div>

          <div className="profile-area">

            <div className="profile-avatar">
              {user.name?.charAt(0)?.toUpperCase() || "U"}
            </div>

            <div className="profile-info">
              <strong>{user.name}</strong>
              <span>{user.role}</span>
            </div>

          </div>
        </header>

        {/* WELCOME */}

        <section className="welcome-section" id="dashboard">

          <div>
            <span className="welcome-tag">
              YOUR BILLING OVERVIEW
            </span>

            <h1>
              Welcome back, {user.name}! 👋
            </h1>

            <p>
              Here's an overview of your subscription billing activity.
            </p>
          </div>

          <div className="welcome-decoration">✦</div>

        </section>

        {/* STATISTICS */}

        <section className="stats-grid">

          <div className="stat-card blue-card">
            <div className="stat-top">
              <span>Total Invoices</span>
              <span className="stat-icon">▤</span>
            </div>

            <h2>{invoices.length}</h2>
            <p>Invoices in current list</p>
          </div>

          <div className="stat-card green-card">
            <div className="stat-top">
              <span>Paid Invoices</span>
              <span className="stat-icon">✓</span>
            </div>

            <h2>{paidInvoices.length}</h2>
            <p>Successfully paid</p>
          </div>

          <div className="stat-card orange-card">
            <div className="stat-top">
              <span>Pending Invoices</span>
              <span className="stat-icon">◷</span>
            </div>

            <h2>{pendingInvoices.length}</h2>
            <p>Awaiting payment</p>
          </div>

          <div className="stat-card purple-card">
            <div className="stat-top">
              <span>Total Billed</span>
              <span className="stat-icon">₹</span>
            </div>

            <h2>{formatCurrency(totalAmount)}</h2>
            <p>Amount in current invoice list</p>
          </div>

        </section>

        {/* PAYMENT OVERVIEW */}

        <section className="overview-grid">

          <div className="overview-card">
            <span className="overview-icon">₹</span>

            <div>
              <p>Total paid amount</p>
              <h2>{formatCurrency(paidAmount)}</h2>
            </div>
          </div>

          <div className="overview-card">
            <span className="overview-icon pending-icon">◷</span>

            <div>
              <p>Pending payments</p>
              <h2>{formatCurrency(pendingAmount)}</h2>
              <small>{pendingInvoices.length} unpaid invoices</small>
            </div>
          </div>

        </section>


        {/* MY SUBSCRIPTIONS */}

        <section className="invoice-section" id="subscriptions">

          <div className="section-heading">
            <div>
              <span className="section-kicker">
                SUBSCRIPTION MANAGEMENT
              </span>

              <h2>My Subscriptions</h2>

              <p>
                View your active subscriptions and generate eligible billing invoices.
              </p>
            </div>

            <button
              className="refresh-button"
              onClick={fetchSubscriptions}
              disabled={subscriptionsLoading}
            >
              ↻ {subscriptionsLoading ? "Refreshing..." : "Refresh"}
            </button>
          </div>

          {subscriptionsLoading ? (
            <p>Loading subscriptions...</p>
          ) : subscriptionsError ? (
            <p className="error-message">{subscriptionsError}</p>
          ) : subscriptions.length === 0 ? (
            <p>You have no subscriptions yet.</p>
          ) : (
            <div className="subscription-list">
              {subscriptions.map((subscription) => (
                <div
                  className="subscription-card"
                  key={subscription.id}
                >
                  <div>
                    <h3>
                      Subscription #{subscription.id}
                    </h3>

                    <p>
                      Plan ID: {subscription.plan_id}
                    </p>

                    <p>
                      Status: {subscription.status}
                    </p>

                    <p>
                      Start Date:{" "}
                      {subscription.start_date
                        ? new Date(subscription.start_date).toLocaleDateString("en-IN")
                        : "N/A"}
                    </p>

                    <p>
                      End Date:{" "}
                      {subscription.end_date
                        ? new Date(subscription.end_date).toLocaleDateString("en-IN")
                        : "Not scheduled"}
                    </p>
                  </div>

                  <button
                    className="refresh-button"
                    onClick={() => generateInvoice(subscription.id)}
                    disabled={
                      subscription.status !== "active" ||
                      subscription.is_paused
                    }
                  >
                    Generate Invoice
                  </button>
                </div>
              ))}
            </div>
          )}

        </section>


        {/* INVOICES */}

        <section className="invoice-section" id="invoices">

          <div className="section-heading">

            <div>
              <span className="section-kicker">
                BILLING MANAGEMENT
              </span>

              <h2>My Invoices</h2>

              <p>
                View, search and download your subscription invoices.
              </p>
            </div>

            <button
              className="refresh-button"
              onClick={() => fetchInvoices()}
              disabled={loading}
            >
              ↻ {loading ? "Refreshing..." : "Refresh"}
            </button>

          </div>
          <div className="invoice-panel">

            <div className="filter-heading">
              <h3>Invoice Records</h3>
              <span>{invoices.length} records loaded</span>
            </div>

            <div className="invoice-filters">

              <input
                type="text"
                placeholder="Search invoice number..."
                value={invoiceNumber}
                onChange={(e) => setInvoiceNumber(e.target.value)}
              />

              <input
                type="date"
                value={invoiceDate}
                onChange={(e) => setInvoiceDate(e.target.value)}
              />

              <select
                value={status}
                onChange={(e) => setStatus(e.target.value)}
              >
                <option value="">All statuses</option>
                <option value="paid">Paid</option>
                <option value="unpaid">Unpaid</option>
                <option value="failed">Failed</option>
                <option value="draft">Draft</option>
                <option value="void">Void</option>
              </select>

              <button className="search-button" onClick={handleSearch}>
                Search
              </button>

              <button className="clear-button" onClick={clearFilters}>
                Clear
              </button>

            </div>

            {error && (
              <p className="invoice-error">{error}</p>
            )}

            {loading ? (
              <div className="empty-state">Loading invoices...</div>
            ) : invoices.length === 0 ? (
              <div className="empty-state">
                <span>▤</span>
                <h3>No invoices found</h3>
                <p>Your generated invoices will appear here.</p>
              </div>
            ) : (
              <div className="invoice-table-wrapper">

                <table className="invoice-table">

                  <thead>
                    <tr>
                      <th>INVOICE NUMBER</th>
                      <th>INVOICE DATE</th>
                      <th>AMOUNT DUE</th>
                      <th>STATUS</th>
                      <th>ACTIONS</th>
                    </tr>
                  </thead>

                  <tbody>
                    {invoices.map((invoice) => (
                      <tr key={invoice.id}>

                        <td className="invoice-number">
                          {invoice.invoice_number}
                        </td>

                        <td>
                          {new Date(invoice.invoice_date).toLocaleDateString()}
                        </td>

                        <td className="amount-cell">
                          {formatCurrency(invoice.total_amount)}
                        </td>

                        <td>
                          <span
                            className={`invoice-status ${
                              (invoice.status || "").toLowerCase()
                            }`}
                          >
                            {invoice.status}
                          </span>
                        </td>

                        <td>
                          <div className="action-buttons">

                            <button
                              className="view-button"
                              onClick={() => viewInvoice(invoice.id)}
                            >
                              View
                            </button>

                            
                            <button
                              className="pdf-button"
                              onClick={() => downloadPDF(invoice)}
                            >
                              ↓ PDF
                            </button>

                            {["unpaid", "failed"].includes(
  (invoice.status || "").toLowerCase()
) && (
  <button
    className="view-button"
    disabled={paymentActionLoading}
    onClick={() => processPayment(invoice.id)}
  >
    {paymentActionLoading
      ? "Processing..."
      : invoice.status.toLowerCase() === "failed"
      ? "Retry Payment"
      : "Pay Now"}
  </button>
)}

                          </div>
                        </td>

                      </tr>
                    ))}
                  </tbody>

                </table>

              </div>
            )}

          </div>
        </section>

        {/* PAYMENTS */}

        <section className="invoice-section" id="payments">

          <div className="section-heading">

            <div>
              <span className="section-kicker">
                PAYMENT MANAGEMENT
              </span>

              <h2>My Payments</h2>

              <p>
                View your payment transactions and their current status.
              </p>
            </div>

            <button
              className="refresh-button"
              onClick={fetchPayments}
              disabled={paymentsLoading}
            >
              ↻ {paymentsLoading ? "Refreshing..." : "Refresh"}
            </button>

          </div>

          <div className="stats-grid">

            <div className="stat-card green-card">
              <div className="stat-top">
                <span>Successful Payments</span>
                <span className="stat-icon">✓</span>
              </div>

              <h2>{successfulPayments.length}</h2>
              <p>Completed transactions</p>
            </div>

            <div className="stat-card orange-card">
              <div className="stat-top">
                <span>Failed Payments</span>
                <span className="stat-icon">!</span>
              </div>

              <h2>{failedPayments.length}</h2>
              <p>Failed transactions</p>
            </div>

          </div>

          {/* FAILED PAYMENT QUEUE */}
<div className="invoice-panel failed-payment-queue">
  <div className="filter-heading">
    <h3>Failed Payment Queue</h3>
    <span>{failedPayments.length} pending attention</span>
  </div>

  {failedPayments.length === 0 ? (
    <div className="empty-state">
      <h3>No failed payments</h3>
      <p>All recorded payments are successful or awaiting processing.</p>
    </div>
  ) : (
    <div className="subscription-list">
      {failedPayments.map((payment) => (
        <div className="subscription-card" key={payment.id}>
          <div>
            <h3>Payment #{payment.id}</h3>
            <p>Invoice ID: {payment.invoice_id}</p>
            <p>Amount: {formatCurrency(payment.amount)}</p>
            <p>Attempts: {payment.attempt_count ?? 0}</p>
            <p>
              Failure reason: {payment.last_failure_reason || "Not available"}
            </p>
            <p>
              Next retry: {payment.next_retry_at
                ? new Date(payment.next_retry_at).toLocaleString("en-IN")
                : payment.retry_exhausted_at
                  ? "Retries exhausted"
                  : "Not scheduled"}
            </p>
            <p>
              Queue status: {payment.retry_exhausted_at
                ? "Retry limit reached"
                : payment.next_retry_at
                  ? "Retry scheduled"
                  : "Awaiting retry schedule"}
            </p>
          </div>

          <button
            className="view-button"
            onClick={() => viewPayment(payment.id)}
          >
            View Details
          </button>
        </div>
      ))}
    </div>
  )}
</div>

          <div className="invoice-panel">

            <div className="filter-heading">
              <h3>Payment Records</h3>
              <span>{payments.length} records loaded</span>
            </div>

            {paymentsError && (
              <p className="invoice-error">{paymentsError}</p>
            )}

            {paymentsLoading ? (
              <div className="empty-state">Loading payments...</div>
            ) : payments.length === 0 ? (
              <div className="empty-state">
                <span>₹</span>
                <h3>No payment records found</h3>
                <p>Your payment transactions will appear here.</p>
              </div>
            ) : (
              <div className="invoice-table-wrapper">

                <table className="invoice-table">

                  <thead>
                    <tr>
                      <th>PAYMENT ID</th>
                      <th>REFERENCE</th>
                      <th>AMOUNT</th>
                      <th>METHOD</th>
                      <th>STATUS</th>
                      <th>PAYMENT DATE</th>
                      <th>ACTIONS</th>
                    </tr>
                  </thead>

                  <tbody>
                    {payments.map((payment) => (
                      <tr key={payment.id}>

                        <td>{payment.id}</td>

                        <td className="invoice-number">
                          {payment.payment_reference || "N/A"}
                        </td>

                        <td className="amount-cell">
                          {formatCurrency(payment.amount)}
                        </td>

                        <td>{payment.payment_method || "N/A"}</td>

                        <td>
                          <span
                            className={`invoice-status ${
                              (payment.status || "").toLowerCase()
                            }`}
                          >
                            {payment.status}
                          </span>
                        </td>

                        <td>
                          {payment.payment_date
                            ? new Date(payment.payment_date).toLocaleDateString()
                            : "N/A"}
                        </td>

                        <td>
  <div className="action-buttons">
    <button
      className="view-button"
      onClick={() => viewPayment(payment.id)}
    >
      View
    </button>

    {payment.status?.toLowerCase() === "success" && (
      <button
        className="view-button"
        onClick={() => processRefund(payment.invoice_id)}
      >
        Calculate Refund
      </button>
    )}
  </div>
</td>

                      </tr>
                    ))}
                  </tbody>

                </table>

              </div>
            )}

          </div>
        </section>

        {/* REFUNDS */}

        <section className="invoice-section" id="refunds">

          <div className="section-heading">

            <div>
              <span className="section-kicker">
                REFUND MANAGEMENT
              </span>

              <h2>My Refunds</h2>

              <p>
                View your refund transactions and processing details.
              </p>
            </div>

            <button
              className="refresh-button"
              onClick={fetchRefunds}
              disabled={refundsLoading}
            >
              ↻ {refundsLoading ? "Refreshing..." : "Refresh"}
            </button>

          </div>

          <div className="overview-grid">

            <div className="overview-card">
              <span className="overview-icon">↩</span>

              <div>
                <p>Total Refunds</p>
                <h2>{refunds.length}</h2>
              </div>
            </div>

            <div className="overview-card">
              <span className="overview-icon">₹</span>

              <div>
                <p>Total Refund Amount</p>
                <h2>{formatCurrency(totalRefundAmount)}</h2>
              </div>
            </div>

          </div>

          <div className="invoice-panel">

            <div className="filter-heading">
              <h3>Refund Records</h3>
              <span>{refunds.length} records loaded</span>
            </div>

            {refundsError && (
              <p className="invoice-error">{refundsError}</p>
            )}

            {refundsLoading ? (
              <div className="empty-state">Loading refunds...</div>
            ) : refunds.length === 0 ? (
              <div className="empty-state">
                <span>↩</span>
                <h3>No refund records found</h3>
                <p>Your processed refunds will appear here.</p>
              </div>
            ) : (
              <div className="invoice-table-wrapper">

                <table className="invoice-table">

                  <thead>
                    <tr>
                      <th>REFUND ID</th>
                      <th>REFERENCE</th>
                      <th>INVOICE ID</th>
                      <th>AMOUNT</th>
                      <th>REASON</th>
                      <th>STATUS</th>
                      <th>PROCESSED DATE</th>
                      <th>ACTIONS</th>
                    </tr>
                  </thead>

                  <tbody>
                    {refunds.map((refund) => (
                      <tr key={refund.refund_id || refund.id}>

                        <td>{refund.refund_id || refund.id}</td>

                        <td className="invoice-number">
                          {refund.refund_reference || "N/A"}
                        </td>

                        <td>{refund.invoice_id || "N/A"}</td>

                        <td className="amount-cell">
                          {formatCurrency(refund.amount)}
                        </td>

                        <td>{refund.reason || "N/A"}</td>

                        <td>
                          <span
                            className={`invoice-status ${
                              (refund.status || "").toLowerCase()
                            }`}
                          >
                            {refund.status}
                          </span>
                        </td>

                        <td>
                          {refund.processed_at
                            ? new Date(refund.processed_at).toLocaleDateString()
                            : "Pending"}
                        </td>

                        <td>
                          <button
                            className="view-button"
                            onClick={() =>
                              viewRefund(refund.refund_id || refund.id)
                            }
                          >
                            View
                          </button>
                        </td>

                      </tr>
                    ))}
                  </tbody>

                </table>

              </div>
            )}

          </div>
        </section>

        {/* FOOTER */}

        <footer className="dashboard-footer">
          <span>© 2026 Subscript Billing Platform</span>
          <span>Subscription Management Made Simple ✦</span>
        </footer>

      </main>

      {/* INVOICE DETAILS MODAL */}

      {selectedInvoice && (
        <div
          className="invoice-modal-overlay"
          onClick={() => setSelectedInvoice(null)}
        >

          <div
            className="invoice-modal"
            onClick={(e) => e.stopPropagation()}
          >

            <button
              className="modal-close"
              onClick={() => setSelectedInvoice(null)}
            >
              ×
            </button>

            <div className="invoice-modal-header">
              <div>
                <span className="section-kicker">BILLING DETAILS</span>
                <h2>Invoice Details</h2>
              </div>

              <button
                className="pdf-button modal-pdf"
                onClick={() => downloadPDF(selectedInvoice)}
              >
                Download Invoice PDF
              </button>
            </div>

            <p><strong>Invoice Number:</strong> {selectedInvoice.invoice_number}</p>
            <p><strong>Customer:</strong> {selectedInvoice.customer_name || "N/A"}</p>
            <p><strong>Email:</strong> {selectedInvoice.customer_email || "N/A"}</p>
            <p><strong>Phone:</strong> {selectedInvoice.customer_phone || "N/A"}</p>
            <p><strong>Plan:</strong> {selectedInvoice.plan_name || "N/A"}</p>
            <p><strong>Billing:</strong> {selectedInvoice.plan_billing_interval || "N/A"}</p>

            <p>
              <strong>Invoice Date:</strong>{" "}
              {new Date(selectedInvoice.invoice_date).toLocaleString()}
            </p>

            <p>
              <strong>Due Date:</strong>{" "}
              {new Date(selectedInvoice.due_date).toLocaleString()}
            </p>

            <p><strong>Base Price:</strong> {formatCurrency(selectedInvoice.subtotal)}</p>
            <p><strong>GST (18%):</strong> {formatCurrency(selectedInvoice.tax_amount)}</p>
            <p>
              <strong>Total Before Credits:</strong>{" "}
              {formatCurrency(
                Number(selectedInvoice.subtotal || 0) +
                Number(selectedInvoice.tax_amount || 0)
              )}
            </p>
            <p><strong>Credit Applied:</strong> {formatCurrency(selectedInvoice.credit_applied || 0)}</p>
            <p><strong>Final Amount Due:</strong> {formatCurrency(selectedInvoice.total_amount)}</p>
            <p><strong>Status:</strong> {selectedInvoice.status?.toUpperCase()}</p>

          </div>
        </div>
      )}

      {/* PAYMENT DETAILS MODAL */}

      {selectedPayment && (
        <div
          className="invoice-modal-overlay"
          onClick={() => setSelectedPayment(null)}
        >

          <div
            className="invoice-modal"
            onClick={(e) => e.stopPropagation()}
          >

            <button
              className="modal-close"
              onClick={() => setSelectedPayment(null)}
            >
              ×
            </button>

            <span className="section-kicker">TRANSACTION DETAILS</span>
            <h2>Payment Details</h2>

            <p><strong>Payment ID:</strong> {selectedPayment.id}</p>
            <p><strong>Invoice Number:</strong> {selectedPayment.invoice_number || "N/A"}</p>
            <p><strong>Payment Reference:</strong> {selectedPayment.payment_reference || "N/A"}</p>
            <p><strong>Transaction ID:</strong> {selectedPayment.transaction_id || "N/A"}</p>
            <p><strong>Amount:</strong> {formatCurrency(selectedPayment.amount)}</p>
            <p><strong>Payment Method:</strong> {selectedPayment.payment_method || "N/A"}</p>
            <p><strong>Status:</strong> {selectedPayment.status?.toUpperCase()}</p>
            <p><strong>Attempt Number:</strong> {selectedPayment.attempt_number ?? "N/A"}</p>
            <p><strong>Failure Reason:</strong> {selectedPayment.failure_reason || "N/A"}</p>

            <p>
              <strong>Payment Date:</strong>{" "}
              {selectedPayment.payment_date
                ? new Date(selectedPayment.payment_date).toLocaleString()
                : "N/A"}
            </p>

            <p>
              <strong>Last Attempt:</strong>{" "}
              {selectedPayment.attempted_at
                ? new Date(selectedPayment.attempted_at).toLocaleString()
                : "N/A"}
            </p>

          </div>
        </div>
      )}

      {/* REFUND DETAILS MODAL */}

      {selectedRefund && (
        <div
          className="invoice-modal-overlay"
          onClick={() => setSelectedRefund(null)}
        >

          <div
            className="invoice-modal"
            onClick={(e) => e.stopPropagation()}
          >

            <button
              className="modal-close"
              onClick={() => setSelectedRefund(null)}
            >
              ×
            </button>

            <span className="section-kicker">REFUND INFORMATION</span>
            <h2>Refund Details</h2>

            <p><strong>Refund ID:</strong> {selectedRefund.refund_id || selectedRefund.id}</p>
            <p><strong>Refund Reference:</strong> {selectedRefund.refund_reference || "N/A"}</p>
            <p><strong>Payment ID:</strong> {selectedRefund.payment_id || "N/A"}</p>
            <p><strong>Invoice ID:</strong> {selectedRefund.invoice_id || "N/A"}</p>
            <p><strong>Refund Amount:</strong> {formatCurrency(selectedRefund.amount)}</p>
            <p><strong>Reason:</strong> {selectedRefund.reason || "N/A"}</p>
            <p><strong>Status:</strong> {selectedRefund.status?.toUpperCase()}</p>

            <p>
              <strong>Processed Date:</strong>{" "}
              {selectedRefund.processed_at
                ? new Date(selectedRefund.processed_at).toLocaleString()
                : "Not processed"}
            </p>

            <p>
              <strong>Created Date:</strong>{" "}
              {selectedRefund.created_at
                ? new Date(selectedRefund.created_at).toLocaleString()
                : "N/A"}
            </p>

          </div>
        </div>
      )}

    </div>
  );
}

export default Dashboard;
