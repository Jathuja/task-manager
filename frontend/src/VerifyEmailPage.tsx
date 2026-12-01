import React, { useState } from "react";
import { Link as RouterLink, useNavigate, useSearchParams } from "react-router-dom";
import { Alert, Box, Button, TextField, Typography } from "@mui/material";
import CheckCircleOutline from "@mui/icons-material/CheckCircleOutline";
import MarkEmailRead from "@mui/icons-material/MarkEmailRead";
import TaskAlt from "@mui/icons-material/TaskAlt";
import { useAuth } from "./AuthContext";
import { authApi } from "./api/services";
import { useToast } from "./context/ToastContext";
import { extractErrorMessage } from "./utils/errors";

export default function VerifyEmailPage() {
  const [searchParams] = useSearchParams();
  const navigate = useNavigate();
  const { user, refreshUser } = useAuth();
  const { showSuccess, showError } = useToast();

  const initialToken = searchParams.get("token")?.trim() || "";
  const [token, setToken] = useState(initialToken);
  const [submitting, setSubmitting] = useState(false);
  const [verifiedEmail, setVerifiedEmail] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const [resendEmail, setResendEmail] = useState(user?.pending_email || user?.email || "");
  const [resending, setResending] = useState(false);

  const handleConfirmVerify = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!token.trim()) {
      setErrorMsg("Verification token is required.");
      return;
    }
    setSubmitting(true);
    setErrorMsg(null);
    try {
      const res = await authApi.verifyEmail(token.trim());
      setVerifiedEmail(res.email);
      showSuccess("Email address verified!");
      if (user) {
        await refreshUser();
      }
    } catch (err) {
      setErrorMsg(extractErrorMessage(err, "Verification failed or link has expired."));
    } finally {
      setSubmitting(false);
    }
  };

  const handleResend = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!resendEmail.trim()) return;
    setResending(true);
    try {
      const res = await authApi.resendVerification(resendEmail.trim());
      showSuccess(res.message);
    } catch (err) {
      showError(extractErrorMessage(err, "Could not resend verification email."));
    } finally {
      setResending(false);
    }
  };

  return (
    <Box
      component="main"
      sx={{
        minHeight: "100vh",
        display: "flex",
        alignItems: "center",
        justifyContent: "center",
        bgcolor: "#F9FAFB",
        px: 2,
      }}
    >
      <Box
        sx={{
          width: "100%",
          maxWidth: "460px",
          bgcolor: "#ffffff",
          borderRadius: "24px",
          p: { xs: 3, sm: 5 },
          border: "1px solid #E5E7EB",
          boxShadow: "0 20px 25px -5px rgba(0, 0, 0, 0.05)",
        }}
      >
        <Box sx={{ display: "flex", alignItems: "center", gap: 1.5, mb: 4, color: "#3f2b96" }}>
          <TaskAlt sx={{ fontSize: 32 }} aria-hidden="true" />
          <Typography variant="h6" sx={{ fontWeight: 800 }}>
            PlanNex.
          </Typography>
        </Box>

        {verifiedEmail ? (
          <Box sx={{ display: "flex", flexDirection: "column", gap: 2.5 }}>
            <Box sx={{ display: "flex", alignItems: "center", gap: 1.5, color: "#059669" }}>
              <CheckCircleOutline sx={{ fontSize: 34 }} aria-hidden="true" />
              <Typography component="h1" variant="h5" sx={{ fontWeight: 800, color: "#111827" }}>
                Email Verified
              </Typography>
            </Box>
            <Typography variant="body1" sx={{ color: "#4B5563" }}>
              <strong>{verifiedEmail}</strong> has been confirmed.
            </Typography>
            <Button
              variant="contained"
              onClick={() => navigate(user ? "/settings" : "/login?verified=1")}
              sx={{
                bgcolor: "#3f2b96",
                "&:hover": { bgcolor: "#2d1e6f" },
                borderRadius: "12px",
                py: 1.5,
                textTransform: "none",
                fontWeight: 700,
              }}
            >
              {user ? "Return to Settings" : "Continue to Sign In"}
            </Button>
          </Box>
        ) : (
          <>
            <Box sx={{ display: "flex", alignItems: "center", gap: 1.5, mb: 1.5, color: "#3f2b96" }}>
              <MarkEmailRead sx={{ fontSize: 30 }} aria-hidden="true" />
              <Typography component="h1" variant="h5" sx={{ fontWeight: 800, color: "#111827" }}>
                Confirm Email Verification
              </Typography>
            </Box>
            <Typography variant="body2" sx={{ color: "#6B7280", mb: 3 }}>
              Click the confirmation button below to complete verifying your email address.
            </Typography>

            {errorMsg && (
              <Alert severity="error" sx={{ mb: 3, borderRadius: "12px" }}>
                {errorMsg}
              </Alert>
            )}

            <form
              onSubmit={handleConfirmVerify}
              style={{ display: "flex", flexDirection: "column", gap: "16px" }}
            >
              {!initialToken && (
                <TextField
                  label="Verification Token"
                  value={token}
                  onChange={(e) => setToken(e.target.value)}
                  fullWidth
                  required
                  InputProps={{ sx: { borderRadius: "12px" } }}
                />
              )}
              <Button
                type="submit"
                variant="contained"
                fullWidth
                disabled={submitting || !token.trim()}
                sx={{
                  bgcolor: "#3f2b96",
                  "&:hover": { bgcolor: "#2d1e6f" },
                  borderRadius: "12px",
                  py: 1.6,
                  textTransform: "none",
                  fontWeight: 700,
                }}
              >
                {submitting ? "Verifying..." : "Verify Email Address"}
              </Button>
            </form>

            <Box sx={{ mt: 4, pt: 3, borderTop: "1px solid #F3F4F6" }}>
              <Typography variant="body2" sx={{ fontWeight: 700, color: "#374151", mb: 1.5 }}>
                Link expired? Request a fresh verification email:
              </Typography>
              <form onSubmit={handleResend} style={{ display: "flex", gap: "8px" }}>
                <TextField
                  size="small"
                  type="email"
                  label="Email address"
                  value={resendEmail}
                  onChange={(e) => setResendEmail(e.target.value)}
                  fullWidth
                  required
                />
                <Button
                  type="submit"
                  variant="outlined"
                  disabled={resending}
                  sx={{ borderRadius: "8px", textTransform: "none", fontWeight: 700 }}
                >
                  {resending ? "Sending..." : "Resend"}
                </Button>
              </form>
            </Box>

            <Typography variant="body2" sx={{ textAlign: "center", mt: 3, color: "#6B7280" }}>
              <RouterLink
                to="/login"
                style={{ color: "#3f2b96", fontWeight: 700, textDecoration: "none" }}
              >
                Back to Sign In
              </RouterLink>
            </Typography>
          </>
        )}
      </Box>
    </Box>
  );
}
