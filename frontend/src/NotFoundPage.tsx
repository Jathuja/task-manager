import React from "react";
import { useNavigate } from "react-router-dom";
import { Box, Button, Typography } from "@mui/material";
import { useAuth } from "./AuthContext";

export default function NotFoundPage() {
  const navigate = useNavigate();
  const { user } = useAuth();

  return (
    <Box
      component="main"
      sx={{
        minHeight: "100vh",
        display: "flex",
        flexDirection: "column",
        alignItems: "center",
        justifyContent: "center",
        bgcolor: "#F9FAFB",
        px: 3,
        textAlign: "center",
        gap: 2,
      }}
    >
      <Typography variant="h2" sx={{ fontWeight: 900, color: "#3f2b96" }}>
        404
      </Typography>
      <Typography component="h1" variant="h5" sx={{ fontWeight: 800, color: "#111827" }}>
        Page not found
      </Typography>
      <Typography variant="body1" sx={{ color: "#6B7280", maxWidth: 400 }}>
        The page you requested does not exist or may have moved.
      </Typography>
      <Button
        variant="contained"
        onClick={() => navigate(user ? "/dashboard" : "/login", { replace: true })}
        sx={{
          bgcolor: "#3f2b96",
          "&:hover": { bgcolor: "#2d1e6f" },
          borderRadius: "12px",
          px: 3,
          py: 1.2,
          textTransform: "none",
          fontWeight: 700,
        }}
      >
        {user ? "Back to Dashboard" : "Go to Sign In"}
      </Button>
    </Box>
  );
}
