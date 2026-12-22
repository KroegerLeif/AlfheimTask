"use client";

import { useEffect, useState } from "react";
import { useTranslations } from "next-intl";
import { Bot, Check, Copy, KeyRound, Lock, RotateCcw, ShieldAlert, ShieldCheck } from "lucide-react";

import type {
  HomeAssistantSettings,
  HomeAssistantSettingsUpdate,
} from "@/features/home-assistant/api/homeAssistantAdapter";
import { ApiClientError } from "@/shared/api/errors";
import { Button } from "@/shared/ui/Button";
import { Card } from "@/shared/ui/Card";
import { StatusBadge, type BadgeTone } from "@/shared/ui/Chip";

export interface HomeAssistantSettingsCardProps {
  settings: HomeAssistantSettings | null;
  mcpEndpointUrl: string;
  webhookEndpointUrl: string;
  onSave: (payload: HomeAssistantSettingsUpdate) => Promise<HomeAssistantSettings>;
}

export function HomeAssistantSettingsCard({
  settings,
  mcpEndpointUrl,
  webhookEndpointUrl,
  onSave,
}: HomeAssistantSettingsCardProps) {
  const tCommon = useTranslations("common");
  const tHa = useTranslations("homeAssistant");
  const tSettings = useTranslations("homeAssistant.settings");

  const [baseUrl, setBaseUrl] = useState(settings?.base_url ?? "");
  const [callbackEnabled, setCallbackEnabled] = useState(settings?.callback_enabled ?? false);
  const [apiTokenInput, setApiTokenInput] = useState("");
  const [webhookSecretInput, setWebhookSecretInput] = useState("");
  const [isSaving, setIsSaving] = useState(false);
  const [saveMessage, setSaveMessage] = useState<string | null>(null);
  const [saveError, setSaveError] = useState<string | null>(null);
  const [copiedTarget, setCopiedTarget] = useState<"mcp" | "webhook" | null>(null);

  useEffect(() => {
    if (!settings) {
      return;
    }
    setBaseUrl(settings.base_url);
    setCallbackEnabled(settings.callback_enabled);
  }, [settings]);

  async function copyToClipboard(target: "mcp" | "webhook", value: string) {
    if (!navigator.clipboard) {
      return;
    }
    try {
      await navigator.clipboard.writeText(value);
      setCopiedTarget(target);
      window.setTimeout(() => setCopiedTarget((prev) => (prev === target ? null : prev)), 2000);
    } catch {
      setCopiedTarget(null);
    }
  }

  function sourceTone(source: "database" | "env" | "none"): BadgeTone {
    if (source === "database") {
      return "primary";
    }
    if (source === "env") {
      return "secondary";
    }
    return "neutral";
  }

  function sourceLabel(source: "database" | "env" | "none"): string {
    if (source === "database") {
      return tSettings("sourceDatabase");
    }
    if (source === "env") {
      return tSettings("sourceEnv");
    }
    return tSettings("sourceNone");
  }

  async function submitPatch(payload: HomeAssistantSettingsUpdate) {
    setIsSaving(true);
    setSaveError(null);
    setSaveMessage(null);
    try {
      const updated = await onSave(payload);
      setBaseUrl(updated.base_url);
      setCallbackEnabled(updated.callback_enabled);
      // Clear write-only secret inputs immediately so secrets never linger in component state.
      setApiTokenInput("");
      setWebhookSecretInput("");
      setSaveMessage(tSettings("savedNotice"));
    } catch (err) {
      if (err instanceof ApiClientError) {
        setSaveError(err.message);
      } else {
        setSaveError(tSettings("saveFailed"));
      }
    } finally {
      setIsSaving(false);
    }
  }

  async function handleFormSubmit(event: React.FormEvent) {
    event.preventDefault();
    if (!settings) {
      return;
    }

    const payload: HomeAssistantSettingsUpdate = {};
    const trimmedBaseUrl = baseUrl.trim();
    if (trimmedBaseUrl && trimmedBaseUrl !== settings.base_url) {
      payload.base_url = trimmedBaseUrl;
    }
    if (callbackEnabled !== settings.callback_enabled) {
      payload.callback_enabled = callbackEnabled;
    }
    const trimmedApiToken = apiTokenInput.trim();
    if (trimmedApiToken) {
      payload.api_token = trimmedApiToken;
    }
    const trimmedWebhookSecret = webhookSecretInput.trim();
    if (trimmedWebhookSecret) {
      payload.webhook_secret = trimmedWebhookSecret;
    }

    if (Object.keys(payload).length === 0) {
      setSaveMessage(tSettings("noChangesNotice"));
      setSaveError(null);
      return;
    }

    await submitPatch(payload);
  }

  const encryptionAvailable = settings?.encryption_available ?? false;

  return (
    <Card tone="low" className="flex flex-col gap-4">
      <div className="flex items-start justify-between gap-2.5">
        <div className="flex items-center gap-2.5">
          <ShieldCheck className="w-5 h-5 text-primary shrink-0" aria-hidden="true" />
          <h2 className="font-headline text-[20px] font-semibold text-on-surface">
            {tHa("integrationCardTitle")}
          </h2>
        </div>
        {settings ? (
          <StatusBadge tone={encryptionAvailable ? "primary" : "secondary"} mono={false}>
            {encryptionAvailable ? tSettings("encryptedBadge") : tSettings("envOnlyBadge")}
          </StatusBadge>
        ) : null}
      </div>

      <p className="text-[13px] leading-5 text-on-surface-variant">{tHa("integrationCardNote")}</p>

      {settings && !encryptionAvailable ? (
        <div
          role="status"
          className="rounded-[12px] bg-secondary-container/60 border border-secondary/30 px-3.5 py-2.5 flex items-start gap-2.5 text-[13px] text-on-surface"
        >
          <ShieldAlert className="w-4 h-4 text-secondary shrink-0 mt-0.5" aria-hidden="true" />
          <span>{tSettings("encryptionUnavailableNotice")}</span>
        </div>
      ) : null}

      {saveError ? (
        <div
          role="alert"
          className="rounded-[12px] bg-error-container text-on-error-container px-3.5 py-2.5 text-[13px]"
        >
          {saveError}
        </div>
      ) : null}

      {saveMessage ? (
        <div
          role="status"
          className="rounded-[12px] bg-primary-container/60 text-on-surface border border-primary/30 px-3.5 py-2 text-[13px]"
        >
          {saveMessage}
        </div>
      ) : null}

      {settings ? (
        <form onSubmit={(event) => void handleFormSubmit(event)} className="flex flex-col gap-3.5">
          <div className="flex flex-col gap-1.5">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <label
                htmlFor="ha-settings-base-url"
                className="text-[13px] font-semibold text-on-surface"
              >
                {tSettings("baseUrlLabel")}
              </label>
              <div className="flex items-center gap-1.5">
                <StatusBadge tone={sourceTone(settings.base_url_source)} mono={false}>
                  {sourceLabel(settings.base_url_source)}
                </StatusBadge>
                {settings.base_url_source === "database" ? (
                  <button
                    type="button"
                    disabled={isSaving}
                    onClick={() => void submitPatch({ base_url: null })}
                    className="inline-flex items-center gap-1 text-[12px] font-medium text-on-surface-variant hover:text-on-surface disabled:opacity-50"
                  >
                    <RotateCcw className="w-3.5 h-3.5" aria-hidden="true" />
                    <span>{tSettings("resetToEnv")}</span>
                  </button>
                ) : null}
              </div>
            </div>
            <input
              id="ha-settings-base-url"
              type="url"
              value={baseUrl}
              onChange={(event) => setBaseUrl(event.target.value)}
              placeholder="http://homeassistant.local:8123"
              disabled={isSaving}
              className="min-h-[44px] px-3.5 rounded-[12px] bg-surface-container text-on-surface border border-outline-variant focus:border-primary focus:outline-none text-[14px] font-mono"
            />
          </div>

          <div className="flex flex-col gap-1.5 rounded-[12px] bg-surface-container px-3.5 py-2.5 border border-outline-variant">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <label
                htmlFor="ha-settings-callback-enabled"
                className="inline-flex items-center gap-2.5 text-[14px] font-medium text-on-surface cursor-pointer"
              >
                <input
                  id="ha-settings-callback-enabled"
                  type="checkbox"
                  checked={callbackEnabled}
                  disabled={isSaving}
                  onChange={(event) => setCallbackEnabled(event.target.checked)}
                  className="w-5 h-5 accent-primary rounded"
                />
                <span>{tSettings("callbackEnabledLabel")}</span>
              </label>
              <div className="flex items-center gap-1.5">
                <StatusBadge tone={sourceTone(settings.callback_enabled_source)} mono={false}>
                  {sourceLabel(settings.callback_enabled_source)}
                </StatusBadge>
                {settings.callback_enabled_source === "database" ? (
                  <button
                    type="button"
                    disabled={isSaving}
                    onClick={() => void submitPatch({ callback_enabled: null })}
                    className="inline-flex items-center gap-1 text-[12px] font-medium text-on-surface-variant hover:text-on-surface disabled:opacity-50"
                  >
                    <RotateCcw className="w-3.5 h-3.5" aria-hidden="true" />
                    <span>{tSettings("resetToEnv")}</span>
                  </button>
                ) : null}
              </div>
            </div>
          </div>

          <div className="flex flex-col gap-1.5">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <label
                htmlFor="ha-settings-api-token"
                className="inline-flex items-center gap-1.5 text-[13px] font-semibold text-on-surface"
              >
                <KeyRound className="w-3.5 h-3.5 text-primary" aria-hidden="true" />
                <span>{tSettings("apiTokenLabel")}</span>
              </label>
              <div className="flex items-center gap-1.5">
                <StatusBadge tone={sourceTone(settings.api_token_source)} mono={false}>
                  {sourceLabel(settings.api_token_source)}
                </StatusBadge>
                {settings.api_token_source === "database" ? (
                  <button
                    type="button"
                    disabled={isSaving}
                    onClick={() => void submitPatch({ api_token: null })}
                    className="inline-flex items-center gap-1 text-[12px] font-medium text-on-surface-variant hover:text-on-surface disabled:opacity-50"
                  >
                    <RotateCcw className="w-3.5 h-3.5" aria-hidden="true" />
                    <span>{tSettings("clearOverride")}</span>
                  </button>
                ) : null}
              </div>
            </div>
            <input
              id="ha-settings-api-token"
              type="password"
              autoComplete="new-password"
              value={apiTokenInput}
              disabled={isSaving || !encryptionAvailable}
              onChange={(event) => setApiTokenInput(event.target.value)}
              placeholder={
                settings.api_token_configured
                  ? tSettings("secretKeepPlaceholder")
                  : tSettings("apiTokenPlaceholder")
              }
              className="min-h-[44px] px-3.5 rounded-[12px] bg-surface-container text-on-surface border border-outline-variant focus:border-primary focus:outline-none text-[14px] disabled:opacity-60"
            />
          </div>

          <div className="flex flex-col gap-1.5">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <label
                htmlFor="ha-settings-webhook-secret"
                className="inline-flex items-center gap-1.5 text-[13px] font-semibold text-on-surface"
              >
                <Lock className="w-3.5 h-3.5 text-primary" aria-hidden="true" />
                <span>{tSettings("webhookSecretLabel")}</span>
              </label>
              <div className="flex items-center gap-1.5">
                <StatusBadge tone={sourceTone(settings.webhook_secret_source)} mono={false}>
                  {sourceLabel(settings.webhook_secret_source)}
                </StatusBadge>
                {settings.webhook_secret_source === "database" ? (
                  <button
                    type="button"
                    disabled={isSaving}
                    onClick={() => void submitPatch({ webhook_secret: null })}
                    className="inline-flex items-center gap-1 text-[12px] font-medium text-on-surface-variant hover:text-on-surface disabled:opacity-50"
                  >
                    <RotateCcw className="w-3.5 h-3.5" aria-hidden="true" />
                    <span>{tSettings("clearOverride")}</span>
                  </button>
                ) : null}
              </div>
            </div>
            <input
              id="ha-settings-webhook-secret"
              type="password"
              autoComplete="new-password"
              value={webhookSecretInput}
              disabled={isSaving || !encryptionAvailable}
              onChange={(event) => setWebhookSecretInput(event.target.value)}
              placeholder={
                settings.webhook_secret_configured
                  ? tSettings("secretKeepPlaceholder")
                  : tSettings("webhookSecretPlaceholder")
              }
              className="min-h-[44px] px-3.5 rounded-[12px] bg-surface-container text-on-surface border border-outline-variant focus:border-primary focus:outline-none text-[14px] disabled:opacity-60"
            />
          </div>

          <div className="flex items-center justify-between gap-2 pt-1">
            <span className="text-[12px] text-on-surface-variant">
              {tSettings("envOnlyFooterNote")}
            </span>
            <Button type="submit" variant="primary" size="md" disabled={isSaving}>
              {isSaving ? tCommon("loading") : tSettings("saveButton")}
            </Button>
          </div>
        </form>
      ) : null}

      <div className="flex flex-col gap-3 pt-2 border-t border-outline-variant/60">
        <div className="flex flex-col gap-1.5">
          <span className="inline-flex items-center gap-1.5 text-[13px] font-semibold text-on-surface">
            <Lock className="w-4 h-4 text-primary" aria-hidden="true" />
            {tSettings("webhookEndpointLabel")}
          </span>
          <div className="flex items-center gap-2">
            <code className="flex-1 truncate rounded-[12px] bg-surface-container px-3 py-2.5 border border-outline-variant font-mono text-[12px] text-on-surface">
              {webhookEndpointUrl}
            </code>
            <Button
              variant="secondary"
              size="md"
              onClick={() => void copyToClipboard("webhook", webhookEndpointUrl)}
            >
              {copiedTarget === "webhook" ? (
                <Check className="w-4 h-4 text-primary" aria-hidden="true" />
              ) : (
                <Copy className="w-4 h-4" aria-hidden="true" />
              )}
              <span>{copiedTarget === "webhook" ? tCommon("copied") : tCommon("copy")}</span>
            </Button>
          </div>
        </div>

        <div className="flex flex-col gap-1.5">
          <span className="inline-flex items-center gap-1.5 text-[13px] font-semibold text-on-surface">
            <Bot className="w-4 h-4 text-primary" aria-hidden="true" />
            {tHa("mcpEndpointLabel")}
          </span>
          <div className="flex items-center gap-2">
            <code className="flex-1 truncate rounded-[12px] bg-surface-container px-3 py-2.5 border border-outline-variant font-mono text-[12px] text-on-surface">
              {mcpEndpointUrl}
            </code>
            <Button
              variant="secondary"
              size="md"
              onClick={() => void copyToClipboard("mcp", mcpEndpointUrl)}
            >
              {copiedTarget === "mcp" ? (
                <Check className="w-4 h-4 text-primary" aria-hidden="true" />
              ) : (
                <Copy className="w-4 h-4" aria-hidden="true" />
              )}
              <span>{copiedTarget === "mcp" ? tCommon("copied") : tCommon("copy")}</span>
            </Button>
          </div>
        </div>
      </div>
    </Card>
  );
}
