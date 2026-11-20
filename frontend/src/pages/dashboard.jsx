
import { useCallback, useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { jsPDF } from "jspdf";
import API from "../services/api";
import "./dashboard.css";

function Dashboard() {
  const navigate = useNavigate();

  const [user, setUser] = useState(null);
  const [invoices, setInvoices] = useState([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [invoiceNumber, setInvoiceNumber] = useState("");
  const [invoiceDate, setInvoiceDate] = useState("");
  const [status, setStatus] = useState("");
  const [selectedInvoice, setSelectedInvoice] = useState(null);

  const getAuthHeaders = () => ({
    Authorization: `Bearer ${localStorage.getItem("access_token")}`,
  });

  // FETCH INVOICES WITH SEARCH AND FILTERS
  const fetchInvoices = useCallback(async (filters = {}) => {
    setLoading(true);
    setError("");

    try {
      const response = await API.get("/invoices", {
        headers: getAuthHeaders(),
        params: filters,
      });

      setInvoices(response.data);
    } catch (err) {
      setError(
        err.response?.data?.detail || "Unable to load invoices."
      );
    } finally {
      setLoading(false);
    }
  }, []);

  // FETCH LOGGED-IN USER AND INVOICES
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
        await fetchInvoices();
      } catch {
        localStorage.removeItem("access_token");
        navigate("/login");
      }
    };

    fetchDashboard();
  }, [navigate, fetchInvoices]);

  // SEARCH INVOICES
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

  // CLEAR FILTERS
  const clearFilters = () => {
    setInvoiceNumber("");
    setInvoiceDate("");
    setStatus("");
    fetchInvoices();
  };

  // VIEW INVOICE DETAILS
  const viewInvoice = async (id) => {
    setError("");

    try {
      const response = await API.get(`/invoices/${id}`, {
        headers: getAuthHeaders(),
      });

      setSelectedInvoice(response.data);
    } catch (err) {
      setError(
        err.response?.data?.detail || "Unable to load invoice details."
      );
    }
  };

  // DOWNLOAD INVOICE AS PDF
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
      `Payment Status: ${invoice.status.toUpperCase()}`,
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
      `Subtotal: Rs. ${Number(invoice.subtotal).toFixed(2)}`,
      `Tax: Rs. ${Number(invoice.tax_amount).toFixed(2)}`,
      `Credit Applied: Rs. ${Number(invoice.credit_applied || 0).toFixed(2)}`,
      `Amount Due: Rs. ${Number(invoice.total_amount).toFixed(2)}`,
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

  // LOGOUT
  const handleLogout = () => {
    localStorage.removeItem("access_token");
    navigate("/login");
  };

  if (!user) {
    return <p>Loading dashboard...</p>;
  }

  return (
    <div className="dashboard-container">
      <header className="dashboard-header">
        <h2>Subscription Billing System</h2>
        <button onClick={handleLogout}>Logout</button>
      </header>

      <main className="dashboard-content">
        <h1>Welcome, {user.name}!</h1>
        <p>Email: {user.email}</p>
        <p>Role: {user.role}</p>

        <section className="invoice-section">
          <h2>My Invoices</h2>
          <p>View and download your subscription invoices.</p>

          <div className="invoice-filters">
            <input
              type="text"
              placeholder="Search invoice number"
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
              <option value="draft">Draft</option>
              <option value="void">Void</option>
            </select>

            <button onClick={handleSearch}>Search</button>

            <button className="clear-button" onClick={clearFilters}>
              Clear
            </button>
          </div>

          {error && <p className="invoice-error">{error}</p>}

          {loading ? (
            <p>Loading invoices...</p>
          ) : invoices.length === 0 ? (
            <p>No invoices found.</p>
          ) : (
            <div className="invoice-table-wrapper">
              <table className="invoice-table">
                <thead>
                  <tr>
                    <th>Invoice Number</th>
                    <th>Invoice Date</th>
                    <th>Amount Due</th>
                    <th>Status</th>
                    <th>Actions</th>
                  </tr>
                </thead>

                <tbody>
                  {invoices.slice(0, 15).map((invoice) => (
                    <tr key={invoice.id}>
                      <td>{invoice.invoice_number}</td>

                      <td>
                        {new Date(invoice.invoice_date).toLocaleDateString()}
                      </td>

                      <td>
                        Rs. {Number(invoice.total_amount).toFixed(2)}
                      </td>

                      <td>
                        <span className={`invoice-status ${invoice.status}`}>
                          {invoice.status}
                        </span>
                      </td>

                      <td>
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
                          PDF
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      </main>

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

            <h2>Invoice Details</h2>

            <p>
              <strong>Invoice Number:</strong>{" "}
              {selectedInvoice.invoice_number}
            </p>

            <p>
              <strong>Customer:</strong>{" "}
              {selectedInvoice.customer_name || "N/A"}
            </p>

            <p>
              <strong>Email:</strong>{" "}
              {selectedInvoice.customer_email || "N/A"}
            </p>

            <p>
              <strong>Phone:</strong>{" "}
              {selectedInvoice.customer_phone || "N/A"}
            </p>

            <p>
              <strong>Plan:</strong>{" "}
              {selectedInvoice.plan_name || "N/A"}
            </p>

            <p>
              <strong>Billing:</strong>{" "}
              {selectedInvoice.plan_billing_interval || "N/A"}
            </p>

            <p>
              <strong>Invoice Date:</strong>{" "}
              {new Date(selectedInvoice.invoice_date).toLocaleString()}
            </p>

            <p>
              <strong>Due Date:</strong>{" "}
              {new Date(selectedInvoice.due_date).toLocaleString()}
            </p>

            <p>
              <strong>Subtotal:</strong>{" "}
              Rs. {Number(selectedInvoice.subtotal).toFixed(2)}
            </p>

            <p>
              <strong>Tax:</strong>{" "}
              Rs. {Number(selectedInvoice.tax_amount).toFixed(2)}
            </p>

            <p>
              <strong>Credit Applied:</strong>{" "}
              Rs. {Number(selectedInvoice.credit_applied || 0).toFixed(2)}
            </p>

            <p>
              <strong>Amount Due:</strong>{" "}
              Rs. {Number(selectedInvoice.total_amount).toFixed(2)}
            </p>

            <p>
              <strong>Status:</strong>{" "}
              {selectedInvoice.status.toUpperCase()}
            </p>

            <button
              className="pdf-button"
              onClick={() => downloadPDF(selectedInvoice)}
            >
              Download PDF
            </button>
          </div>
        </div>
      )}
    </div>
  );
}

export default Dashboard;
