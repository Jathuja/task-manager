import React, { useEffect, useState } from "react";
import { Alert, Button } from "@mui/material";
import {
  Briefcase,
  Building,
  Camera,
  CheckCircle2,
  KeyRound,
  LogOut,
  Mail,
  Save,
  Shield,
  Trash2,
  User as UserIcon,
} from "lucide-react";
import { useNavigate } from "react-router-dom";
import { useAuth } from "./AuthContext";
import Sidebar from "./Sidebar";
import { authApi, userApi } from "./api/services";
import ConfirmDialog from "./components/ConfirmDialog";
import PageHeader from "./components/PageHeader";
import { resolveBackendAssetUrl } from "./config/env";
import { useToast } from "./context/ToastContext";
import { extractErrorMessage } from "./utils/errors";

const ALLOWED_AVATAR_TYPES = new Set(["image/jpeg", "image/png", "image/webp"]);
const MAX_AVATAR_BYTES = 5 * 1024 * 1024;

export default function SettingsPage() {
  const { user, updateLocalUser, logout } = useAuth();
  const { showSuccess, showError } = useToast();
  const navigate = useNavigate();

  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState("");
  const [emailConfirmPassword, setEmailConfirmPassword] = useState("");
  const [role, setRole] = useState("");
  const [department, setDepartment] = useState("");

  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [previewUrl, setPreviewUrl] = useState<string | null>(null);

  const [savingProfile, setSavingProfile] = useState(false);
  const [profileError, setProfileError] = useState<string | null>(null);
  const [resendingPending, setResendingPending] = useState(false);

  const [oldPassword, setOldPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [savingPassword, setSavingPassword] = useState(false);
  const [passwordError, setPasswordError] = useState<string | null>(null);

  const [confirmSignOutAll, setConfirmSignOutAll] = useState(false);

  useEffect(() => {
    if (!user) return;
    setFullName(user.full_name || "");
    setEmail(user.email || "");
    setRole(user.role || "Team Member");
    setDepartment(user.department || "Engineering");
  }, [user]);

  useEffect(() => {
    return () => {
      if (previewUrl) {
        URL.revokeObjectURL(previewUrl);
      }
    };
  }, [previewUrl]);

  const handleFileChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    if (!ALLOWED_AVATAR_TYPES.has(file.type)) {
      setProfileError("Please select a JPEG, PNG, or WEBP image.");
      return;
    }
    if (file.size > MAX_AVATAR_BYTES) {
      setProfileError("Image must be 5 MB or smaller.");
      return;
    }
    setProfileError(null);
    if (previewUrl) URL.revokeObjectURL(previewUrl);
    setSelectedFile(file);
    setPreviewUrl(URL.createObjectURL(file));
  };

  const handleRemovePicture = async () => {
    setProfileError(null);
    setSavingProfile(true);
    try {
      const updated = await userApi.updateMe({ profile_picture_url: null });
      if (previewUrl) URL.revokeObjectURL(previewUrl);
      setPreviewUrl(null);
      setSelectedFile(null);
      updateLocalUser(updated);
      showSuccess("Profile picture removed.");
    } catch (err) {
      setProfileError(extractErrorMessage(err, "Could not remove profile picture."));
    } finally {
      setSavingProfile(false);
    }
  };

  const handleSaveProfile = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!user) return;
    setProfileError(null);

    const normalizedEmail = email.trim().toLowerCase();
    const emailChanged = normalizedEmail !== (user.email || "").toLowerCase();
    const isGoogleOnly = user.auth_provider === "google";

    if (emailChanged && !isGoogleOnly && !emailConfirmPassword) {
      setProfileError("Please enter your current password to change your email address.");
      return;
    }

    setSavingProfile(true);
    try {
      let nextProfilePicUrl = user.profile_picture_url;
      if (selectedFile) {
        const uploaded = await userApi.uploadProfilePicture(selectedFile);
        nextProfilePicUrl = uploaded.profile_picture_url;
      }

      const updated = await userApi.updateMe({
        full_name: fullName.trim() || null,
        role: role.trim() || null,
        department: department.trim() || null,
        ...(nextProfilePicUrl !== user.profile_picture_url
          ? { profile_picture_url: nextProfilePicUrl }
          : {}),
        ...(emailChanged
          ? {
              email: normalizedEmail,
              ...(isGoogleOnly ? {} : { old_password: emailConfirmPassword }),
            }
          : {}),
      });

      if (previewUrl) URL.revokeObjectURL(previewUrl);
      setPreviewUrl(null);
      setSelectedFile(null);
      setEmailConfirmPassword("");
      updateLocalUser(updated);
      showSuccess(
        emailChanged
          ? "Profile updated! Check your new email inbox to verify the email change."
          : "Profile updated."
      );
    } catch (err) {
      setProfileError(extractErrorMessage(err, "Failed to update profile."));
    } finally {
      setSavingProfile(false);
    }
  };

  const handleResendPendingEmail = async () => {
    if (!user?.pending_email) return;
    setResendingPending(true);
    try {
      const res = await authApi.resendVerification(user.pending_email);
      showSuccess(res.message);
    } catch (err) {
      showError(extractErrorMessage(err, "Could not resend verification email."));
    } finally {
      setResendingPending(false);
    }
  };

  const handleChangePassword = async (e: React.FormEvent) => {
    e.preventDefault();
    setPasswordError(null);

    if (newPassword.length < 8 || !/[A-Za-z]/.test(newPassword) || !/\d/.test(newPassword)) {
      setPasswordError("New password must be 8-128 characters with at least one letter and one digit.");
      return;
    }
    if (newPassword !== confirmPassword) {
      setPasswordError("New passwords do not match.");
      return;
    }

    setSavingPassword(true);
    try {
      await userApi.updateMe({
        old_password: oldPassword,
        password: newPassword,
      });
      showSuccess("Password updated. Please sign in with your new password.");
      await logout();
      navigate("/login", { replace: true });
    } catch (err) {
      setPasswordError(extractErrorMessage(err, "Failed to update password."));
    } finally {
      setSavingPassword(false);
    }
  };

  const displayAvatar = previewUrl || resolveBackendAssetUrl(user?.profile_picture_url);
  const userInitial = (user?.full_name || user?.username || "U").charAt(0).toUpperCase();
  const isGoogleOnly = user?.auth_provider === "google";
  const emailChanged = email.trim().toLowerCase() !== (user?.email || "").toLowerCase();

  return (
    <div className="flex h-screen bg-gray-50 overflow-hidden relative">
      <Sidebar />

      <main className="flex-1 flex flex-col p-4 sm:p-6 lg:p-8 overflow-y-auto">
        <PageHeader
          title="Account Settings"
          subtitle="Manage your profile, security, and active sessions"
        />

        <div className="grid grid-cols-1 xl:grid-cols-3 gap-6 max-w-6xl">
          {/* Profile & Avatar */}
          <section className="xl:col-span-2 bg-white rounded-3xl p-6 sm:p-8 border border-gray-100 shadow-xs">
            <div className="flex flex-wrap items-center justify-between gap-2 mb-6">
              <h2 className="text-lg font-bold text-gray-900 flex items-center gap-2">
                <UserIcon size={20} className="text-indigo-600" aria-hidden="true" />
                Profile Information
              </h2>
              <span className="inline-flex items-center gap-1.5 text-xs font-bold px-3 py-1 rounded-full bg-indigo-50 text-indigo-700 border border-indigo-100">
                Sign-in:{" "}
                {user?.auth_provider === "google"
                  ? "Google Account"
                  : user?.auth_provider === "local+google" || user?.auth_provider === "both"
                  ? "Google & Password"
                  : "Email & Password"}
              </span>
            </div>

            {profileError && (
              <Alert severity="error" onClose={() => setProfileError(null)} sx={{ mb: 3, borderRadius: "12px" }}>
                {profileError}
              </Alert>
            )}

            {user?.pending_email && (
              <Alert
                severity="info"
                sx={{ mb: 3, borderRadius: "12px" }}
                action={
                  <Button
                    color="inherit"
                    size="small"
                    disabled={resendingPending}
                    onClick={() => void handleResendPendingEmail()}
                    sx={{ fontWeight: 700, textTransform: "none" }}
                  >
                    {resendingPending ? "Sending..." : "Resend link"}
                  </Button>
                }
              >
                Pending email change to <strong>{user.pending_email}</strong>. Verify your new
                inbox to finalize it.
              </Alert>
            )}

            <div className="flex flex-wrap items-center gap-5 mb-6 pb-6 border-b border-gray-100">
              <div className="w-20 h-20 rounded-2xl bg-gradient-to-tr from-amber-500 to-amber-600 flex items-center justify-center text-white text-2xl font-extrabold overflow-hidden shadow-md">
                {displayAvatar ? (
                  <img
                    src={displayAvatar}
                    alt={user?.username || "Profile"}
                    className="w-full h-full object-cover"
                  />
                ) : (
                  userInitial
                )}
              </div>

              <div className="flex flex-wrap items-center gap-3">
                <label className="flex items-center gap-2 px-4 py-2 bg-indigo-50 text-indigo-700 hover:bg-indigo-100 rounded-xl text-sm font-bold cursor-pointer transition-colors">
                  <Camera size={16} aria-hidden="true" />
                  <span>Upload Avatar</span>
                  <input
                    type="file"
                    accept="image/jpeg,image/png,image/webp"
                    onChange={handleFileChange}
                    className="hidden"
                  />
                </label>

                {user?.profile_picture_url && (
                  <button
                    type="button"
                    onClick={() => void handleRemovePicture()}
                    disabled={savingProfile}
                    className="flex items-center gap-1.5 px-3.5 py-2 text-sm font-bold text-red-600 hover:bg-red-50 rounded-xl transition-colors"
                  >
                    <Trash2 size={15} aria-hidden="true" />
                    Remove
                  </button>
                )}
              </div>
            </div>

            <form onSubmit={handleSaveProfile} className="flex flex-col gap-5">
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                <div>
                  <label htmlFor="settings-username" className="block text-sm font-bold text-gray-700 mb-1.5">
                    Username
                  </label>
                  <input
                    id="settings-username"
                    type="text"
                    value={user?.username || ""}
                    disabled
                    className="w-full px-4 py-2.5 bg-gray-100 border border-gray-200 rounded-xl text-sm font-semibold text-gray-500 cursor-not-allowed"
                  />
                </div>
                <div>
                  <label htmlFor="settings-fullname" className="block text-sm font-bold text-gray-700 mb-1.5">
                    Full Name
                  </label>
                  <input
                    id="settings-fullname"
                    type="text"
                    value={fullName}
                    onChange={(e) => setFullName(e.target.value)}
                    className="w-full px-4 py-2.5 bg-gray-50 border border-gray-200 rounded-xl text-sm font-medium focus:bg-white focus:outline-none focus:ring-2 focus:ring-indigo-500"
                  />
                </div>
              </div>

              <div>
                <div className="flex items-center justify-between mb-1.5">
                  <label
                    htmlFor="settings-email"
                    className="flex items-center gap-1.5 text-sm font-bold text-gray-700"
                  >
                    <Mail size={14} aria-hidden="true" /> Email Address
                  </label>
                  {user?.email_verified && (
                    <span className="flex items-center gap-1 text-xs font-bold text-emerald-700 bg-emerald-50 px-2 py-0.5 rounded-full">
                      <CheckCircle2 size={12} aria-hidden="true" /> Verified
                    </span>
                  )}
                </div>
                <input
                  id="settings-email"
                  type="email"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  required
                  className="w-full px-4 py-2.5 bg-gray-50 border border-gray-200 rounded-xl text-sm font-medium focus:bg-white focus:outline-none focus:ring-2 focus:ring-indigo-500"
                />
              </div>

              {emailChanged && !isGoogleOnly && (
                <div>
                  <label
                    htmlFor="settings-email-pw"
                    className="block text-sm font-bold text-gray-700 mb-1.5"
                  >
                    Current Password (required to change email)
                  </label>
                  <input
                    id="settings-email-pw"
                    type="password"
                    value={emailConfirmPassword}
                    onChange={(e) => setEmailConfirmPassword(e.target.value)}
                    required
                    className="w-full px-4 py-2.5 bg-gray-50 border border-gray-200 rounded-xl text-sm font-medium focus:bg-white focus:outline-none focus:ring-2 focus:ring-indigo-500"
                  />
                </div>
              )}

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                <div>
                  <label
                    htmlFor="settings-role"
                    className="flex items-center gap-1.5 text-sm font-bold text-gray-700 mb-1.5"
                  >
                    <Briefcase size={14} aria-hidden="true" /> Role
                  </label>
                  <input
                    id="settings-role"
                    type="text"
                    value={role}
                    onChange={(e) => setRole(e.target.value)}
                    className="w-full px-4 py-2.5 bg-gray-50 border border-gray-200 rounded-xl text-sm font-medium focus:bg-white focus:outline-none focus:ring-2 focus:ring-indigo-500"
                  />
                </div>
                <div>
                  <label
                    htmlFor="settings-dept"
                    className="flex items-center gap-1.5 text-sm font-bold text-gray-700 mb-1.5"
                  >
                    <Building size={14} aria-hidden="true" /> Department
                  </label>
                  <input
                    id="settings-dept"
                    type="text"
                    value={department}
                    onChange={(e) => setDepartment(e.target.value)}
                    className="w-full px-4 py-2.5 bg-gray-50 border border-gray-200 rounded-xl text-sm font-medium focus:bg-white focus:outline-none focus:ring-2 focus:ring-indigo-500"
                  />
                </div>
              </div>

              <div className="flex justify-end pt-2">
                <button
                  type="submit"
                  disabled={savingProfile}
                  className="flex items-center gap-2 px-6 py-2.5 bg-indigo-600 text-white rounded-xl text-sm font-bold hover:bg-indigo-700 transition-colors disabled:opacity-50 shadow-sm"
                >
                  <Save size={16} aria-hidden="true" />
                  {savingProfile ? "Saving..." : "Save Profile"}
                </button>
              </div>
            </form>
          </section>

          {/* Security & Sessions */}
          <div className="flex flex-col gap-6">
            <section className="bg-white rounded-3xl p-6 border border-gray-100 shadow-xs">
              <h2 className="text-lg font-bold text-gray-900 mb-4 flex items-center gap-2">
                <KeyRound size={20} className="text-indigo-600" aria-hidden="true" />
                Change Password
              </h2>

              {isGoogleOnly ? (
                <p className="text-sm text-gray-600 bg-gray-50 p-4 rounded-2xl border border-gray-100">
                  Your account signs in with Google and does not have a local password.
                </p>
              ) : (
                <>
                  {passwordError && (
                    <Alert
                      severity="error"
                      onClose={() => setPasswordError(null)}
                      sx={{ mb: 2.5, borderRadius: "12px" }}
                    >
                      {passwordError}
                    </Alert>
                  )}
                  <form onSubmit={handleChangePassword} className="flex flex-col gap-4">
                    <div>
                      <label htmlFor="sec-old-pw" className="block text-sm font-bold text-gray-700 mb-1">
                        Current Password
                      </label>
                      <input
                        id="sec-old-pw"
                        type="password"
                        required
                        autoComplete="current-password"
                        value={oldPassword}
                        onChange={(e) => setOldPassword(e.target.value)}
                        className="w-full px-3.5 py-2.5 bg-gray-50 border border-gray-200 rounded-xl text-sm focus:bg-white focus:outline-none focus:ring-2 focus:ring-indigo-500"
                      />
                    </div>
                    <div>
                      <label htmlFor="sec-new-pw" className="block text-sm font-bold text-gray-700 mb-1">
                        New Password
                      </label>
                      <input
                        id="sec-new-pw"
                        type="password"
                        required
                        autoComplete="new-password"
                        value={newPassword}
                        onChange={(e) => setNewPassword(e.target.value)}
                        className="w-full px-3.5 py-2.5 bg-gray-50 border border-gray-200 rounded-xl text-sm focus:bg-white focus:outline-none focus:ring-2 focus:ring-indigo-500"
                      />
                    </div>
                    <div>
                      <label htmlFor="sec-confirm-pw" className="block text-sm font-bold text-gray-700 mb-1">
                        Confirm New Password
                      </label>
                      <input
                        id="sec-confirm-pw"
                        type="password"
                        required
                        autoComplete="new-password"
                        value={confirmPassword}
                        onChange={(e) => setConfirmPassword(e.target.value)}
                        className="w-full px-3.5 py-2.5 bg-gray-50 border border-gray-200 rounded-xl text-sm focus:bg-white focus:outline-none focus:ring-2 focus:ring-indigo-500"
                      />
                    </div>
                    <button
                      type="submit"
                      disabled={savingPassword}
                      className="w-full py-2.5 bg-gray-900 text-white rounded-xl text-sm font-bold hover:bg-gray-800 transition-colors disabled:opacity-50"
                    >
                      {savingPassword ? "Updating..." : "Update Password"}
                    </button>
                  </form>
                </>
              )}
            </section>

            <section className="bg-white rounded-3xl p-6 border border-gray-100 shadow-xs">
              <h2 className="text-lg font-bold text-gray-900 mb-2 flex items-center gap-2">
                <Shield size={20} className="text-indigo-600" aria-hidden="true" />
                Sessions
              </h2>
              <p className="text-xs text-gray-600 mb-4">
                Sign out from this browser or revoke all active sessions across your devices.
              </p>
              <button
                type="button"
                onClick={() => setConfirmSignOutAll(true)}
                className="w-full flex items-center justify-center gap-2 py-2.5 bg-red-50 text-red-700 hover:bg-red-100 rounded-xl text-sm font-bold transition-colors"
              >
                <LogOut size={16} aria-hidden="true" />
                Sign Out All Devices
              </button>
            </section>
          </div>
        </div>
      </main>

      <ConfirmDialog
        open={confirmSignOutAll}
        title="Sign Out All Devices"
        description="This will revoke all active PlanNex sessions across your browsers and mobile devices."
        confirmLabel="Sign Out All"
        onConfirm={() => {
          setConfirmSignOutAll(false);
          void logout({ revokeAll: true }).then(() => navigate("/login", { replace: true }));
        }}
        onCancel={() => setConfirmSignOutAll(false)}
      />
    </div>
  );
}
