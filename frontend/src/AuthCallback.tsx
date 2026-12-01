import React, { useEffect, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { Alert, Box, Button, CircularProgress, Typography } from "@mui/material";
import { useAuth } from "./AuthContext";
import { authApi } from "./api/services";
import { extractErrorMessage } from "./utils/errors";

// Track exchanged single-use codes across React 19 StrictMode remounts
const inFlightOrUsedCodes = new Set<string>();

export default function AuthCallback() {
  const [searchParams] = useSearchParams();
  const navigate = useNavigate();
  const { loginWithToken } = useAuth();
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  useEffect(() => {
    const code = searchParams.get("code")?.trim();
    const error = searchParams.get("error")?.trim();

    if (error) {
      navigate(`/login?error=${encodeURIComponent(error)}`, { replace: true });
      return;
    }

    if (!code) {
      navigate("/login?error=Missing+authentication+handoff+code.", { replace: true });
      return;
    }

    if (inFlightOrUsedCodes.has(code)) {
      return;
    }
    inFlightOrUsedCodes.add(code);

    let active = true;
    (async () => {
      try {
        const tokens = await authApi.exchangeGoogleCode(code);
        await loginWithToken(tokens.access_token);
        if (active) {
          navigate("/dashboard", { replace: true });
        }
      } catch (err) {
        if (active) {
          setErrorMsg(extractErrorMessage(err, "Google sign-in could not be completed."));
        }
      }
    })();

    return () => {
      active = false;
    };
  }, [searchParams, loginWithToken, navigate]);

  if (errorMsg) {
    return (
      <Box
        component="main"
        sx={{
          minHeight: "100vh",
          display: "flex",
          flexDirection: "column",
          alignItems: "center",
          justifyContent: "center",
          gap: 2.5,
          px: 2,
          bgcolor: "#F9FAFB",
        }}
      >
        <Alert severity="error" sx={{ maxWidth: 440, borderRadius: "12px" }}>
          {errorMsg}
        </Alert>
        <Button
          variant="contained"
          onClick={() => navigate("/login", { replace: true })}
          sx={{
            bgcolor: "#3f2b96",
            "&:hover": { bgcolor: "#2d1e6f" },
            borderRadius: "10px",
            textTransform: "none",
            fontWeight: 700,
          }}
        >
          Back to Sign In
        </Button>
      </Box>
    );
  }

  return (
    <Box
      component="main"
      sx={{
        display: "flex",
        flexDirection: "column",
        alignItems: "center",
        justifyContent: "center",
        minHeight: "100vh",
        bgcolor: "#F9FAFB",
        gap: 2,
      }}
    >
      <CircularProgress sx={{ color: "#3f2b96" }} />
      <Typography variant="h6" sx={{ fontWeight: 700, color: "#374151" }}>
        Completing your sign in...
      </Typography>
      <Typography variant="body2" sx={{ color: "#6B7280" }}>
        Exchanging secure sign-in session with PlanNex.
      </Typography>
    </Box>
  );
}
