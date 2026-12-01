import React, { useEffect, useState } from "react";
import { Link as RouterLink, useNavigate, useSearchParams } from "react-router-dom";
import {
  Alert,
  Box,
  Button,
  Collapse,
  IconButton,
  InputAdornment,
  TextField,
  Typography,
} from "@mui/material";
import TaskAlt from "@mui/icons-material/TaskAlt";
import Visibility from "@mui/icons-material/Visibility";
import VisibilityOff from "@mui/icons-material/VisibilityOff";
import { useAuth } from "./AuthContext";
import { authApi } from "./api/services";
import { useToast } from "./context/ToastContext";
import { GoogleAuthStatus } from "./types";
import { extractErrorMessage, extractErrorStatus } from "./utils/errors";

export default function Login() {
  const navigate = useNavigate();
  const [searchParams, setSearchParams] = useSearchParams();
  const { loginWithToken, sessionMessage, clearSessionMessage } = useAuth();
  const { showSuccess, showError } = useToast();

  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [authError, setAuthError] = useState<string | null>(null);
  const [infoBanner, setInfoBanner] = useState<string | null>(null);
  const [googleStatus, setGoogleStatus] = useState<GoogleAuthStatus>({ configured: false });

  const [needsVerification, setNeedsVerification] = useState(false);
  const [resendEmail, setResendEmail] = useState("");
  const [resending, setResending] = useState(false);

  useEffect(() => {
    const errorParam = searchParams.get("error");
    const verifiedParam = searchParams.get("verified");
    if (errorParam || verifiedParam) {
      if (errorParam) {
        setAuthError(errorParam);
      }
      if (verifiedParam === "1") {
        setInfoBanner("Your email is verified. You can sign in now.");
      }
      const next = new URLSearchParams(searchParams);
      next.delete("error");
      next.delete("verified");
      setSearchParams(next, { replace: true });
    }
  }, [searchParams, setSearchParams]);

  useEffect(() => {
    if (sessionMessage) {
      setAuthError(sessionMessage);
      clearSessionMessage();
    }
  }, [sessionMessage, clearSessionMessage]);

  useEffect(() => {
    let active = true;
    authApi
      .getGoogleStatus()
      .then((status) => {
        if (active) setGoogleStatus(status);
      })
      .catch(() => {
        if (active) setGoogleStatus({ configured: false });
      });
    return () => {
      active = false;
    };
  }, []);

  const handleGoogleClick = () => {
    if (!googleStatus.configured) {
      setAuthError("Google Sign-In is not configured on this server.");
      return;
    }
    window.location.assign(authApi.getGoogleLoginUrl());
  };

  const handleLogin = async (e: React.FormEvent) => {
    e.preventDefault();
    setAuthError(null);
    setInfoBanner(null);
    setNeedsVerification(false);
    setSubmitting(true);

    try {
      const tokenResp = await authApi.login(username.trim(), password);
      await loginWithToken(tokenResp.access_token);
      navigate("/dashboard", { replace: true });
    } catch (err) {
      const status = extractErrorStatus(err);
      const msg = extractErrorMessage(err, "Login failed. Please check your credentials.");
      setAuthError(msg);
      if (status === 403 && msg.toLowerCase().includes("verif")) {
        setNeedsVerification(true);
      }
    } finally {
      setSubmitting(false);
    }
  };

  const handleResendVerification = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!resendEmail.trim()) return;
    setResending(true);
    try {
      const res = await authApi.resendVerification(resendEmail.trim());
      showSuccess(res.message);
      setInfoBanner(res.message);
      setNeedsVerification(false);
    } catch (err) {
      showError(extractErrorMessage(err, "Could not resend verification email."));
    } finally {
      setResending(false);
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
              fontSize: { xs: "2.1rem", sm: "2.8rem" },
            }}
          >
            Welcome Back!
          </Typography>
          <Typography variant="body1" sx={{ color: "#6B7280", mb: 4, fontSize: "1.1rem" }}>
            Please enter your login details below
          </Typography>

          <Collapse in={Boolean(infoBanner)} sx={{ width: "100%", mb: 2 }}>
            <Alert
              severity="success"
              onClose={() => setInfoBanner(null)}
              sx={{ borderRadius: "12px" }}
            >
              {infoBanner}
            </Alert>
          </Collapse>

          <Collapse in={Boolean(authError)} sx={{ width: "100%", mb: 3 }}>
            <Alert
              severity="error"
              onClose={() => setAuthError(null)}
              sx={{ borderRadius: "12px", border: "1px solid #FECACA" }}
            >
              {authError}
            </Alert>
          </Collapse>

          {needsVerification && (
            <Box
              component="form"
              onSubmit={handleResendVerification}
              sx={{
                mb: 3,
                p: 2,
                borderRadius: "12px",
                bgcolor: "#F9FAFB",
                border: "1px solid #E5E7EB",
                display: "flex",
                flexDirection: "column",
                gap: 1.5,
              }}
            >
              <Typography variant="body2" sx={{ fontWeight: 700, color: "#374151" }}>
                Need a new verification link?
              </Typography>
              <Box sx={{ display: "flex", gap: 1 }}>
                <TextField
                  size="small"
                  type="email"
                  label="Registered email"
                  value={resendEmail}
                  onChange={(e) => setResendEmail(e.target.value)}
                  required
                  fullWidth
                />
                <Button
                  type="submit"
                  variant="contained"
                  disabled={resending}
                  sx={{
                    bgcolor: "#3f2b96",
                    textTransform: "none",
                    fontWeight: 700,
                    whiteSpace: "nowrap",
                    borderRadius: "8px",
                  }}
                >
                  {resending ? "Sending..." : "Resend"}
                </Button>
              </Box>
            </Box>
          )}

          <form
            onSubmit={handleLogin}
            style={{ display: "flex", flexDirection: "column", gap: "20px" }}
            noValidate
          >
            <TextField
              label="Username"
              name="username"
              autoComplete="username"
              variant="outlined"
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              fullWidth
              required
              InputProps={{ sx: { borderRadius: "12px" } }}
            />
            <TextField
              label="Password"
              name="password"
              type={showPassword ? "text" : "password"}
              autoComplete="current-password"
              variant="outlined"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              fullWidth
              required
              InputProps={{
                sx: { borderRadius: "12px" },
                endAdornment: (
                  <InputAdornment position="end">
                    <IconButton
                      aria-label={showPassword ? "Hide password" : "Show password"}
                      onClick={() => setShowPassword((prev) => !prev)}
                      edge="end"
                    >
                      {showPassword ? <VisibilityOff /> : <Visibility />}
                    </IconButton>
                  </InputAdornment>
                ),
              }}
            />

            <Box sx={{ display: "flex", justifyContent: "flex-end", mt: -1 }}>
              <RouterLink
                to="/forgot-password"
                style={{
                  color: "#43359E",
                  fontSize: "0.875rem",
                  fontWeight: 600,
                  textDecoration: "none",
                }}
              >
                Forgot password?
              </RouterLink>
            </Box>

            <Button
              type="submit"
              variant="contained"
              fullWidth
              size="large"
              disabled={submitting || !username.trim() || !password}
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
              {submitting ? "Signing in..." : "Sign In"}
            </Button>
          </form>

          <Box sx={{ display: "flex", alignItems: "center", my: 4 }}>
            <Box sx={{ flex: 1, height: "1px", bgcolor: "#E5E7EB" }} />
            <Typography sx={{ px: 2, color: "#6B7280", fontSize: "0.875rem", fontWeight: 500 }}>
              Or
            </Typography>
            <Box sx={{ flex: 1, height: "1px", bgcolor: "#E5E7EB" }} />
          </Box>

          <Button
            variant="outlined"
            fullWidth
            size="large"
            onClick={handleGoogleClick}
            disabled={!googleStatus.configured}
            sx={{
              color: "#374151",
              borderColor: "#E5E7EB",
              borderRadius: "12px",
              py: 1.5,
              textTransform: "none",
              fontWeight: 600,
              fontSize: "1rem",
              "&:hover": { borderColor: "#D1D5DB", bgcolor: "#F9FAFB" },
            }}
            startIcon={
              <svg width="20" height="20" viewBox="0 0 24 24" aria-hidden="true">
                <path
                  fill="#4285F4"
                  d="M23.745 12.27c0-.7-.06-1.4-.19-2.07H12v4.51h6.6c-.29 1.52-1.14 2.82-2.4 3.68v3.05h3.88c2.27-2.09 3.665-5.17 3.665-9.17z"
                />
                <path
                  fill="#34A853"
                  d="M12 24c3.24 0 5.95-1.08 7.93-2.91l-3.88-3.05c-1.08.72-2.45 1.16-4.05 1.16-3.12 0-5.77-2.11-6.72-4.96H1.29v3.14C3.26 21.3 7.37 24 12 24z"
                />
                <path
                  fill="#FBBC05"
                  d="M5.28 14.24c-.24-.72-.38-1.49-.38-2.24s.14-1.52.38-2.24V6.62H1.29C.47 8.24 0 10.06 0 12s.47 3.76 1.29 5.38l3.99-3.14z"
                />
                <path
                  fill="#EA4335"
                  d="M12 4.75c1.77 0 3.35.61 4.6 1.8l3.42-3.42C17.95 1.19 15.24 0 12 0 7.37 0 3.26 2.7 1.29 6.62l3.99 3.14c.95-2.85 3.6-4.96 6.72-4.96z"
                />
              </svg>
            }
          >
            {googleStatus.configured ? "Sign in with Google" : "Google Sign-In Unavailable"}
          </Button>

          <Typography variant="body2" sx={{ textAlign: "center", mt: 4, color: "#6B7280" }}>
            Don&apos;t have an account?{" "}
            <RouterLink
              to="/register"
              style={{ color: "#3f2b96", fontWeight: 700, textDecoration: "none" }}
            >
              Sign up
            </RouterLink>
          </Typography>
        </Box>
      </Box>

      <Box
        sx={{
          flex: 1,
          display: { xs: "none", lg: "flex" },
          p: 3,
          bgcolor: "#ffffff",
        }}
      >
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
          <Box
            sx={{
              position: "absolute",
              top: "-10%",
              right: "-10%",
              width: "400px",
              height: "400px",
              borderRadius: "50%",
              background: "rgba(255,255,255,0.06)",
              filter: "blur(60px)",
            }}
          />
          <Box
            sx={{
              position: "absolute",
              bottom: "20%",
              left: "-5%",
              width: "300px",
              height: "300px",
              borderRadius: "50%",
              background: "rgba(63,43,150,0.35)",
              filter: "blur(80px)",
            }}
          />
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
            Manage your tasks &amp; projects smoothly with PlanNex.
          </Typography>
        </Box>
      </Box>
    </Box>
  );
}
