import React, { useState } from "react";
import { Link as RouterLink } from "react-router-dom";
import { Alert, Box, Button, TextField, Typography } from "@mui/material";
import CheckCircleOutline from "@mui/icons-material/CheckCircleOutline";
import TaskAlt from "@mui/icons-material/TaskAlt";
import { authApi } from "./api/services";
import { extractErrorMessage } from "./utils/errors";

export default function ForgotPassword() {
  const [email, setEmail] = useState("");
  const [submitted, setSubmitted] = useState(false);
  const [loading, setLoading] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setErrorMsg(null);
    setLoading(true);
    try {
      await authApi.forgotPassword(email.trim().toLowerCase());
      setSubmitted(true);
    } catch (err) {
      setErrorMsg(extractErrorMessage(err, "Failed to process reset request. Please try again."));
    } finally {
      setLoading(false);
    }
  };

  return (
    <Box sx={{ display: "flex", minHeight: "100vh", width: "100%", bgcolor: "#fff" }}>
      <Box
        component="main"
        sx={{
          flex: 1,
          display: "flex",
          flexDirection: "column",
          justifyContent: "center",
          px: { xs: 3, sm: 8, md: 12, lg: 16 },
          py: 4,
          backgroundColor: "#ffffff",
        }}
      >
        <Box sx={{ width: "100%", maxWidth: "440px", margin: "0 auto" }}>
          <Box sx={{ display: "flex", alignItems: "center", gap: 1.5, mb: 6, color: "#3f2b96" }}>
            <TaskAlt sx={{ fontSize: 36 }} aria-hidden="true" />
            <Typography
              variant="h5"
              sx={{ fontWeight: 800, letterSpacing: "-0.5px", fontSize: "28px" }}
            >
              PlanNex.
            </Typography>
          </Box>

          <Typography
            component="h1"
            variant="h3"
            sx={{
              fontWeight: 800,
              mb: 1,
              letterSpacing: "-1.5px",
              color: "#111827",
              fontSize: { xs: "2rem", sm: "2.5rem" },
            }}
          >
            Forgot Password?
          </Typography>
          <Typography variant="body1" sx={{ color: "#6B7280", mb: 4, fontSize: "1.05rem" }}>
            Enter your email address and we&apos;ll send you a reset link.
          </Typography>

          {errorMsg && (
            <Alert severity="error" onClose={() => setErrorMsg(null)} sx={{ mb: 3, borderRadius: "12px" }}>
              {errorMsg}
            </Alert>
          )}

          {submitted ? (
            <Box
              sx={{
                p: 3.5,
                bgcolor: "#ECFDF5",
                borderRadius: "16px",
                border: "1px solid #A7F3D0",
                mb: 3,
              }}
            >
              <Box sx={{ display: "flex", alignItems: "center", gap: 1.5, color: "#059669", mb: 1 }}>
                <CheckCircleOutline aria-hidden="true" />
                <Typography variant="h6" sx={{ fontWeight: 700, color: "#065F46" }}>
                  Check your email
                </Typography>
              </Box>
              <Typography variant="body2" sx={{ color: "#047857" }}>
                If an account exists for <strong>{email}</strong>, a password reset link has been
                sent.
              </Typography>
            </Box>
          ) : (
            <form
              onSubmit={handleSubmit}
              style={{ display: "flex", flexDirection: "column", gap: "20px" }}
            >
              <TextField
                label="Email Address"
                name="email"
                type="email"
                autoComplete="email"
                variant="outlined"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                fullWidth
                required
                InputProps={{ sx: { borderRadius: "12px" } }}
              />
              <Button
                type="submit"
                variant="contained"
                fullWidth
                size="large"
                disabled={loading || !email.trim()}
                sx={{
                  bgcolor: "#3f2b96",
                  "&:hover": { bgcolor: "#2d1e6f" },
                  borderRadius: "12px",
                  py: 1.8,
                  textTransform: "none",
                  fontWeight: 700,
                  fontSize: "1rem",
                  boxShadow: "0 10px 15px -3px rgba(63, 43, 150, 0.2)",
                }}
              >
                {loading ? "Sending..." : "Send Reset Link"}
              </Button>
            </form>
          )}

          <Typography variant="body2" sx={{ textAlign: "center", mt: 4, color: "#6B7280" }}>
            Remember your password?{" "}
            <RouterLink
              to="/login"
              style={{ color: "#3f2b96", fontWeight: 700, textDecoration: "none" }}
            >
              Back to Sign In
            </RouterLink>
          </Typography>
        </Box>
      </Box>

      <Box sx={{ flex: 1, display: { xs: "none", lg: "flex" }, p: 3, bgcolor: "#ffffff" }}>
        <Box
          sx={{
            flex: 1,
            borderRadius: "24px",
            background: "linear-gradient(135deg, #000000 0%, #3f2b96 55%, #a8c0ff 100%)",
            display: "flex",
            flexDirection: "column",
            justifyContent: "flex-end",
            p: 8,
            color: "#fff",
            position: "relative",
            overflow: "hidden",
            boxShadow: "inset 0 0 100px rgba(0,0,0,0.4)",
          }}
        >
          <Typography
            variant="h3"
            sx={{
              fontWeight: 800,
              lineHeight: 1.25,
              maxWidth: "85%",
              position: "relative",
              zIndex: 1,
              textShadow: "0 4px 12px rgba(0,0,0,0.3)",
              letterSpacing: "-0.5px",
            }}
          >
            Secure your account with PlanNex.
          </Typography>
        </Box>
      </Box>
    </Box>
  );
}
