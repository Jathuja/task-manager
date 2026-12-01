import React, { useEffect, useState } from "react";
import { Alert, Dialog, DialogContent, DialogTitle, IconButton } from "@mui/material";
import { X } from "lucide-react";
import { useAuth } from "./AuthContext";
import { userApi } from "./api/services";
import { useToast } from "./context/ToastContext";
import { extractErrorMessage } from "./utils/errors";

interface ProfileSettingsModalProps {
  open: boolean;
  onClose: () => void;
}

export default function ProfileSettingsModal({ open, onClose }: ProfileSettingsModalProps) {
  const { user, updateLocalUser } = useAuth();
  const { showSuccess } = useToast();

  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState("");
  const [oldPassword, setOldPassword] = useState("");
  const [saving, setSaving] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  useEffect(() => {
    if (open && user) {
      setFullName(user.full_name || "");
      setEmail(user.email || "");
      setOldPassword("");
      setErrorMsg(null);
    }
  }, [open, user]);

  const emailChanged = email.trim().toLowerCase() !== (user?.email || "").toLowerCase();
  const isGoogleOnly = user?.auth_provider === "google";

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!user) return;
    setErrorMsg(null);

    if (emailChanged && !isGoogleOnly && !oldPassword) {
      setErrorMsg("Current password is required to change email.");
      return;
    }

    setSaving(true);
    try {
      const updated = await userApi.updateMe({
        full_name: fullName.trim() || null,
        ...(emailChanged
          ? {
              email: email.trim().toLowerCase(),
              ...(isGoogleOnly ? {} : { old_password: oldPassword }),
            }
          : {}),
      });
      updateLocalUser(updated);
      showSuccess(emailChanged ? "Profile updated. Verify your new email." : "Profile updated.");
      onClose();
    } catch (err) {
      setErrorMsg(extractErrorMessage(err, "Failed to update profile."));
    } finally {
      setSaving(false);
    }
  };

  return (
    <Dialog open={open} onClose={saving ? undefined : onClose} maxWidth="xs" fullWidth>
      <DialogTitle sx={{ display: "flex", justifyContent: "space-between", alignItems: "center", fontWeight: 800 }}>
        <span>Edit Profile</span>
        <IconButton onClick={onClose} disabled={saving} aria-label="Close modal" size="small">
          <X size={18} />
        </IconButton>
      </DialogTitle>
      <DialogContent>
        {errorMsg && (
          <Alert severity="error" sx={{ mb: 2, borderRadius: "10px" }}>
            {errorMsg}
          </Alert>
        )}
        <form onSubmit={handleSubmit} className="flex flex-col gap-4 mt-1">
          <div>
            <label htmlFor="modal-fullname" className="block text-sm font-bold text-gray-700 mb-1">
              Full Name
            </label>
            <input
              id="modal-fullname"
              type="text"
              value={fullName}
              onChange={(e) => setFullName(e.target.value)}
              className="w-full px-3.5 py-2.5 bg-gray-50 border border-gray-200 rounded-xl text-sm"
            />
          </div>
          <div>
            <label htmlFor="modal-email" className="block text-sm font-bold text-gray-700 mb-1">
              Email
            </label>
            <input
              id="modal-email"
              type="email"
              required
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              className="w-full px-3.5 py-2.5 bg-gray-50 border border-gray-200 rounded-xl text-sm"
            />
          </div>
          {emailChanged && !isGoogleOnly && (
            <div>
              <label htmlFor="modal-email-pw" className="block text-sm font-bold text-gray-700 mb-1">
                Current Password
              </label>
              <input
                id="modal-email-pw"
                type="password"
                required
                value={oldPassword}
                onChange={(e) => setOldPassword(e.target.value)}
                className="w-full px-3.5 py-2.5 bg-gray-50 border border-gray-200 rounded-xl text-sm"
              />
            </div>
          )}
          <div className="flex justify-end gap-2 pt-2">
            <button
              type="button"
              onClick={onClose}
              disabled={saving}
              className="px-4 py-2 rounded-xl text-sm font-bold text-gray-600 hover:bg-gray-100"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={saving}
              className="px-5 py-2 rounded-xl text-sm font-bold bg-indigo-600 text-white hover:bg-indigo-700 disabled:opacity-50"
            >
              {saving ? "Saving..." : "Save"}
            </button>
          </div>
        </form>
      </DialogContent>
    </Dialog>
  );
}
