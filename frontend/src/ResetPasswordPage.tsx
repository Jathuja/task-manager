import React, { useState } from "react";
import { Link as RouterLink, useNavigate, useSearchParams } from "react-router-dom";
import {
  Alert,
  Box,
  Button,
  IconButton,
  InputAdornment,
  TextField,
  Typography,
} from "@mui/material";
import CheckCircleOutline from "@mui/icons-material/CheckCircleOutline";
import TaskAlt from "@mui/icons-material/TaskAlt";
import Visibility from "@mui/icons-material/Visibility";
import VisibilityOff from "@mui/icons-material/VisibilityOff";
import { authApi } from "./api/services";
import { extractErrorMessage } from "./utils/errors";

export default function ResetPasswordPage() {
  const [searchParams] = useSearchParams();
  const navigate = useNavigate();

  const initialToken = searchParams.get("token")?.trim() || "";
  const [token, setToken] = useState(initialToken);
  const [newPassword, setNewPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [completed, setCompleted] = useState(false);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setErrorMsg(null);

    if (!token.trim()) {
      setErrorMsg("Reset token is missing. Please open the link from your email.");
      return;
    }
    if (newPassword.length < 8 || !/[A-Za-z]/.test(newPassword) || !/\d/.test(newPassword)) {
      setErrorMsg("Password must be 8-128 characters and include a letter and a digit.");
      return;
    }
    if (newPassword !== confirmPassword) {
      setErrorMsg("Passwords do not match.");
      return;
    }

    setSubmitting(true);
    try {
      await authApi.resetPassword(token.trim(), newPassword);
      setCompleted(true);
    } catch (err) {
      setErrorMsg(extractErrorMessage(err, "Password reset failed or token expired."));
    } finally {
      setSubmitting(false);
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
          boxShadow: "0 20px 25px -5px rgba(0,0,0,0.05)",
        }}
      >
        <Box sx={{ display: "flex", alignItems: "center", gap: 1.5, mb: 4, color: "#3f2b96" }}>
          <TaskAlt sx={{ fontSize: 32 }} aria-hidden="true" />
          <Typography variant="h6" sx={{ fontWeight: 800 }}>
            PlanNex.
          </Typography>
        </Box>

        {completed ? (
          <Box sx={{ display: "flex", flexDirection: "column", gap: 2.5 }}>
            <Box sx={{ display: "flex", alignItems: "center", gap: 1.5, color: "#059669" }}>
              <CheckCircleOutline sx={{ fontSize: 34 }} aria-hidden="true" />
              <Typography component="h1" variant="h5" sx={{ fontWeight: 800, color: "#111827" }}>
                Password Reset Complete
              </Typography>
            </Box>
            <Typography variant="body1" sx={{ color: "#4B5563" }}>
              Your password has been updated and active sessions were signed out. Sign in with
              your new password.
            </Typography>
            <Button
              variant="contained"
              onClick={() => navigate("/login")}
              sx={{
                bgcolor: "#3f2b96",
                "&:hover": { bgcolor: "#2d1e6f" },
                borderRadius: "12px",
                py: 1.5,
                textTransform: "none",
                fontWeight: 700,
              }}
            >
              Sign In
            </Button>
          </Box>
        ) : (
          <>
            <Typography component="h1" variant="h5" sx={{ fontWeight: 800, color: "#111827", mb: 1 }}>
              Set New Password
            </Typography>
            <Typography variant="body2" sx={{ color: "#6B7280", mb: 3 }}>
              Choose a strong password for your PlanNex account.
            </Typography>

            {errorMsg && (
              <Alert severity="error" sx={{ mb: 3, borderRadius: "12px" }}>
                {errorMsg}
              </Alert>
            )}

            <form
              onSubmit={handleSubmit}
              style={{ display: "flex", flexDirection: "column", gap: "18px" }}
            >
              {!initialToken && (
                <TextField
                  label="Reset Token"
                  value={token}
                  onChange={(e) => setToken(e.target.value)}
                  fullWidth
                  required
                  InputProps={{ sx: { borderRadius: "12px" } }}
                />
              )}
              <TextField
                label="New Password"
                type={showPassword ? "text" : "password"}
                autoComplete="new-password"
                value={newPassword}
                onChange={(e) => setNewPassword(e.target.value)}
                fullWidth
                required
                helperText="8-128 characters with at least one letter and one digit"
                InputProps={{
                  sx: { borderRadius: "12px" },
                  endAdornment: (
                    <InputAdornment position="end">
                      <IconButton
                        aria-label={showPassword ? "Hide password" : "Show password"}
                        onClick={() => setShowPassword((p) => !p)}
                        edge="end"
                      >
                        {showPassword ? <VisibilityOff /> : <Visibility />}
                      </IconButton>
                    </InputAdornment>
                  ),
                }}
              />
              <TextField
                label="Confirm New Password"
                type={showPassword ? "text" : "password"}
                autoComplete="new-password"
                value={confirmPassword}
                onChange={(e) => setConfirmPassword(e.target.value)}
                fullWidth
                required
                InputProps={{ sx: { borderRadius: "12px" } }}
              />
              <Button
                type="submit"
                variant="contained"
                fullWidth
                disabled={submitting || !newPassword || !confirmPassword}
                sx={{
                  bgcolor: "#3f2b96",
                  "&:hover": { bgcolor: "#2d1e6f" },
                  borderRadius: "12px",
                  py: 1.6,
                  textTransform: "none",
                  fontWeight: 700,
                }}
              >
                {submitting ? "Updating..." : "Reset Password"}
              </Button>
            </form>

            <Typography variant="body2" sx={{ textAlign: "center", mt: 3, color: "#6B7280" }}>
              <RouterLink
                to="/forgot-password"
                style={{ color: "#3f2b96", fontWeight: 700, textDecoration: "none" }}
              >
                Request a new reset link
              </RouterLink>
            </Typography>
          </>
        )}
      </Box>
    </Box>
  );
}
