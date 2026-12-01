import React, { useEffect, useState } from "react";
import { Link as RouterLink, useNavigate } from "react-router-dom";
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
import MarkEmailRead from "@mui/icons-material/MarkEmailRead";
import TaskAlt from "@mui/icons-material/TaskAlt";
import Visibility from "@mui/icons-material/Visibility";
import VisibilityOff from "@mui/icons-material/VisibilityOff";
import { authApi } from "./api/services";
import { useToast } from "./context/ToastContext";
import { GoogleAuthStatus } from "./types";
import { extractErrorMessage } from "./utils/errors";

const USERNAME_RE = /^[A-Za-z0-9][A-Za-z0-9_.-]{1,30}[A-Za-z0-9]$/;

export function validateRegistrationInputs(
  username: string,
  email: string,
  password: string
): string | null {
  const cleanUser = username.trim();
  const cleanEmail = email.trim().toLowerCase();

  if (!USERNAME_RE.test(cleanUser) || cleanUser.includes("..")) {
    return "Username must be 3-32 characters of letters, numbers, '.', '_' or '-', starting and ending with a letter or number.";
  }
  if (!cleanEmail.includes("@")) {
    return "Please enter a valid email address.";
  }
  if (password.length < 8 || password.length > 128) {
    return "Password must be between 8 and 128 characters.";
  }
  if (!/[A-Za-z]/.test(password) || !/\d/.test(password)) {
    return "Password must contain at least one letter and one digit.";
  }
  const lowerPwd = password.toLowerCase();
  if (lowerPwd.includes(cleanUser.toLowerCase())) {
    return "Password must not contain your username.";
  }
  const localPart = cleanEmail.split("@")[0];
  if (localPart.length >= 3 && lowerPwd.includes(localPart)) {
    return "Password must not contain part of your email address.";
  }
  return null;
}

export default function Register() {
  const navigate = useNavigate();
  const { showSuccess, showError } = useToast();

  const [username, setUsername] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [registeredEmail, setRegisteredEmail] = useState<string | null>(null);
  const [resending, setResending] = useState(false);
  const [googleStatus, setGoogleStatus] = useState<GoogleAuthStatus>({ configured: false });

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
      setErrorMsg("Google Sign-In is not configured on this server.");
      return;
    }
    window.location.assign(authApi.getGoogleLoginUrl());
  };

  const handleRegister = async (e: React.FormEvent) => {
    e.preventDefault();
    setErrorMsg(null);

    const validationError = validateRegistrationInputs(username, email, password);
    if (validationError) {
      setErrorMsg(validationError);
      return;
    }

    setSubmitting(true);
    try {
      const created = await authApi.register({
        username: username.trim(),
        email: email.trim().toLowerCase(),
        password,
      });
      setRegisteredEmail(created.email);
      showSuccess("Account created! Check your email to verify before signing in.");
    } catch (err) {
      setErrorMsg(extractErrorMessage(err, "Registration failed. Please try again."));
    } finally {
      setSubmitting(false);
    }
  };

  const handleResend = async () => {
    if (!registeredEmail) return;
    setResending(true);
    try {
      const res = await authApi.resendVerification(registeredEmail);
      showSuccess(res.message);
    } catch (err) {
      showError(extractErrorMessage(err, "Failed to resend verification email."));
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

          {registeredEmail ? (
            <Box
              sx={{
                p: 4,
                borderRadius: "20px",
                border: "1px solid #E5E7EB",
                bgcolor: "#F9FAFB",
                display: "flex",
                flexDirection: "column",
                gap: 2.5,
              }}
            >
              <Box sx={{ display: "flex", alignItems: "center", gap: 1.5, color: "#3f2b96" }}>
                <MarkEmailRead sx={{ fontSize: 34 }} aria-hidden="true" />
                <Typography component="h1" variant="h5" sx={{ fontWeight: 800, color: "#111827" }}>
                  Check your email
                </Typography>
              </Box>
              <Typography variant="body1" sx={{ color: "#4B5563" }}>
                We sent a verification link to <strong>{registeredEmail}</strong>. Please confirm
                your email address before signing in.
              </Typography>
              <Box sx={{ display: "flex", gap: 1.5, flexWrap: "wrap" }}>
                <Button
                  variant="contained"
                  onClick={() => navigate("/login")}
                  sx={{
                    bgcolor: "#3f2b96",
                    "&:hover": { bgcolor: "#2d1e6f" },
                    borderRadius: "10px",
                    textTransform: "none",
                    fontWeight: 700,
                  }}
                >
                  Go to Sign In
                </Button>
                <Button
                  variant="outlined"
                  onClick={handleResend}
                  disabled={resending}
                  sx={{ borderRadius: "10px", textTransform: "none", fontWeight: 600 }}
                >
                  {resending ? "Resending..." : "Resend verification email"}
                </Button>
              </Box>
            </Box>
          ) : (
            <>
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
                Create Account!
              </Typography>
              <Typography variant="body1" sx={{ color: "#6B7280", mb: 4, fontSize: "1.1rem" }}>
                Please enter your details to sign up
              </Typography>

              <Collapse in={Boolean(errorMsg)} sx={{ width: "100%", mb: 3 }}>
                <Alert
                  severity="error"
                  onClose={() => setErrorMsg(null)}
                  sx={{ borderRadius: "12px", border: "1px solid #FECACA" }}
                >
                  {errorMsg}
                </Alert>
              </Collapse>

              <form
                onSubmit={handleRegister}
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
                  helperText="3-32 characters using letters, numbers, '.', '_', or '-'"
                  InputProps={{ sx: { borderRadius: "12px" } }}
                />
                <TextField
                  label="Email"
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
                <TextField
                  label="Password"
                  name="password"
                  type={showPassword ? "text" : "password"}
                  autoComplete="new-password"
                  variant="outlined"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  fullWidth
                  required
                  helperText="8-128 characters with at least one letter and one number"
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
                <Button
                  type="submit"
                  variant="contained"
                  fullWidth
                  size="large"
                  disabled={submitting || !username.trim() || !email.trim() || !password}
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
                  {submitting ? "Creating account..." : "Sign Up"}
                </Button>
              </form>

              <Box sx={{ display: "flex", alignItems: "center", my: 4 }}>
                <Box sx={{ flex: 1, height: "1px", bgcolor: "#E5E7EB" }} />
                <Typography
                  sx={{ px: 2, color: "#6B7280", fontSize: "0.875rem", fontWeight: 500 }}
                >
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
                {googleStatus.configured ? "Sign up with Google" : "Google Sign-Up Unavailable"}
              </Button>

              <Typography variant="body2" sx={{ textAlign: "center", mt: 4, color: "#6B7280" }}>
                Already have an account?{" "}
                <RouterLink
                  to="/login"
                  style={{ color: "#3f2b96", fontWeight: 700, textDecoration: "none" }}
                >
                  Log in
                </RouterLink>
              </Typography>
            </>
          )}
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
            Start managing your projects securely with PlanNex.
          </Typography>
        </Box>
      </Box>
    </Box>
  );
}
