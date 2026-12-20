"use client";

import { useCallback, useMemo, useState } from "react";
import { useTranslations } from "next-intl";
import {
  Activity,
  Bot,
  Check,
  Copy,
  Play,
  Plus,
  RefreshCw,
  ShieldCheck,
  SlidersHorizontal,
  Trash2,
} from "lucide-react";

import {
  createAutomationRule,
  deleteAutomationRule,
  listAutomationRules,
  listWebhookEvents,
  testAutomationRule,
  updateAutomationRule,
  type AutomationRule,
  type AutomationRuleCreate,
  type AutomationRuleTestResult,
  type AutomationRuleUpdate,
  type WebhookEvent,
} from "@/features/home-assistant/api/homeAssistantAdapter";
import { RuleEditorModal } from "@/features/home-assistant/components/RuleEditorModal";
import { createBrowserApiClient } from "@/shared/api/client";
import { ApiClientError, type SerializedLoadError } from "@/shared/api/errors";
import { Button } from "@/shared/ui/Button";
import { Card } from "@/shared/ui/Card";
import { StatusBadge, type BadgeTone } from "@/shared/ui/Chip";
import { StatusBanner } from "@/shared/ui/StatusBanner";

export interface AutomationsViewProps {
  initialRules: AutomationRule[];
  initialEvents: WebhookEvent[];
  mcpEndpointUrl: string;
  initialError?: SerializedLoadError | null;
}

export function AutomationsView({
  initialRules,
  initialEvents,
  mcpEndpointUrl,
  initialError = null,
}: AutomationsViewProps) {
  const tCommon = useTranslations("common");
  const tErrors = useTranslations("errors");
  const tHa = useTranslations("homeAssistant");

  const apiClient = useMemo(() => createBrowserApiClient(), []);

  const [rules, setRules] = useState<AutomationRule[]>(initialRules);
  const [events, setEvents] = useState<WebhookEvent[]>(initialEvents);
  const [loadError, setLoadError] = useState<SerializedLoadError | null>(initialError);
  const [isRefreshing, setIsRefreshing] = useState(false);
  const [busyRuleId, setBusyRuleId] = useState<string | null>(null);
  const [confirmDeleteRuleId, setConfirmDeleteRuleId] = useState<string | null>(null);
  const [dryRunResults, setDryRunResults] = useState<Record<string, AutomationRuleTestResult>>({});
  const [copiedMcp, setCopiedMcp] = useState(false);

  const [editorOpen, setEditorOpen] = useState(false);
  const [editingRule, setEditingRule] = useState<AutomationRule | null>(null);
  const [isSavingModal, setIsSavingModal] = useState(false);

  const refreshAll = useCallback(async () => {
    setIsRefreshing(true);
    try {
      const [rulesRes, eventsRes] = await Promise.all([
        listAutomationRules(apiClient),
        listWebhookEvents(apiClient),
      ]);
      setRules(rulesRes.items);
      setEvents(eventsRes.items);
      setLoadError(null);
    } catch (err) {
      if (err instanceof ApiClientError) {
        setLoadError({ kind: err.kind, message: err.message, code: err.code });
      } else {
        setLoadError({
          kind: "network",
          message: tErrors("unexpectedError"),
          code: "unknown",
        });
      }
    } finally {
      setIsRefreshing(false);
    }
  }, [apiClient, tErrors]);

  async function handleToggleEnabled(rule: AutomationRule) {
    setBusyRuleId(rule.id);
    try {
      const updated = await updateAutomationRule(apiClient, rule.id, {
        enabled: !rule.enabled,
      });
      setRules((prev) => prev.map((item) => (item.id === rule.id ? updated : item)));
      setLoadError(null);
    } catch (err) {
      if (err instanceof ApiClientError) {
        setLoadError({ kind: err.kind, message: err.message, code: err.code });
      }
    } finally {
      setBusyRuleId(null);
    }
  }

  async function handleDryRun(rule: AutomationRule) {
    setBusyRuleId(rule.id);
    try {
      const result = await testAutomationRule(apiClient, rule.id, {
        dry_run: true,
        invoke_callback: false,
        update_if_open: false,
      });
      setDryRunResults((prev) => ({ ...prev, [rule.id]: result }));
      setLoadError(null);
    } catch (err) {
      if (err instanceof ApiClientError) {
        setLoadError({ kind: err.kind, message: err.message, code: err.code });
      }
    } finally {
      setBusyRuleId(null);
    }
  }

  async function handleDeleteRule(rule: AutomationRule) {
    setBusyRuleId(rule.id);
    try {
      await deleteAutomationRule(apiClient, rule.id);
      setRules((prev) => prev.filter((item) => item.id !== rule.id));
      setConfirmDeleteRuleId((prev) => (prev === rule.id ? null : prev));
      setLoadError(null);
    } catch (err) {
      if (err instanceof ApiClientError) {
        setLoadError({ kind: err.kind, message: err.message, code: err.code });
      }
    } finally {
      setBusyRuleId(null);
    }
  }

  async function handleCreateRule(payload: AutomationRuleCreate) {
    setIsSavingModal(true);
    try {
      const created = await createAutomationRule(apiClient, payload);
      setRules((prev) => [created, ...prev]);
      setEditorOpen(false);
      setLoadError(null);
    } catch (err) {
      if (err instanceof ApiClientError) {
        setLoadError({ kind: err.kind, message: err.message, code: err.code });
      }
    } finally {
      setIsSavingModal(false);
    }
  }

  async function handleUpdateRule(ruleId: string, payload: AutomationRuleUpdate) {
    setIsSavingModal(true);
    try {
      const updated = await updateAutomationRule(apiClient, ruleId, payload);
      setRules((prev) => prev.map((item) => (item.id === ruleId ? updated : item)));
      setEditorOpen(false);
      setEditingRule(null);
      setLoadError(null);
    } catch (err) {
      if (err instanceof ApiClientError) {
        setLoadError({ kind: err.kind, message: err.message, code: err.code });
      }
    } finally {
      setIsSavingModal(false);
    }
  }

  async function handleCopyMcp() {
    if (!navigator.clipboard) {
      return;
    }
    try {
      await navigator.clipboard.writeText(mcpEndpointUrl);
      setCopiedMcp(true);
      window.setTimeout(() => setCopiedMcp(false), 2000);
    } catch {
      setCopiedMcp(false);
    }
  }

  function outcomeTone(outcome: WebhookEvent["outcome"]): BadgeTone {
    if (outcome === "created" || outcome === "reopened" || outcome === "updated") {
      return "primary";
    }
    if (outcome === "failed") {
      return "error";
    }
    if (outcome === "skipped" || outcome === "pending") {
      return "secondary";
    }
    return "neutral";
  }

  return (
    <div className="flex flex-col gap-5 lg:gap-6">
      <section className="flex flex-col lg:flex-row lg:items-end justify-between gap-4">
        <div className="flex flex-col gap-1">
          <h1 className="font-headline text-[28px] lg:text-[40px] font-bold leading-[34px] lg:leading-[46px] tracking-[-0.25px] lg:tracking-[-0.5px] text-on-surface">
            {tHa("pageTitle")}
          </h1>
          <p className="font-body text-[14px] lg:text-[16px] text-on-surface-variant">
            {tHa("pageSubtitle")}
          </p>
        </div>

        <div className="flex items-center gap-2.5">
          <Button
            variant="secondary"
            size="icon"
            aria-label={tCommon("refresh")}
            disabled={isRefreshing}
            onClick={() => void refreshAll()}
          >
            <RefreshCw
              className={`w-5 h-5 ${isRefreshing ? "animate-spin" : ""}`}
              aria-hidden="true"
            />
          </Button>
          <Button
            variant="primary"
            size="lg"
            onClick={() => {
              setEditingRule(null);
              setEditorOpen(true);
            }}
          >
            <Plus className="w-5 h-5" aria-hidden="true" />
            <span>{tHa("newRuleButton")}</span>
          </Button>
        </div>
      </section>

      {loadError ? (
        <StatusBanner
          tone={loadError.kind === "auth" ? "error" : "warning"}
          icon={loadError.kind === "auth" ? "auth" : "offline"}
          title={
            loadError.kind === "auth"
              ? tErrors("authRequiredTitle")
              : loadError.kind === "database_unavailable"
                ? tErrors("databaseUnavailableTitle")
                : tErrors("backendUnavailableTitle")
          }
          body={
            loadError.kind === "auth"
              ? tErrors("authRequiredBody")
              : loadError.kind === "database_unavailable"
                ? tErrors("databaseUnavailableBody")
                : tErrors("backendUnavailableBody")
          }
          detail={loadError.message}
          retryLabel={tCommon("retry")}
          onRetry={() => void refreshAll()}
        />
      ) : null}

      <div className="grid grid-cols-1 lg:grid-cols-[minmax(0,3fr)_minmax(0,2fr)] gap-5 items-start">
        <section className="flex flex-col gap-3">
          <header className="flex items-center justify-between px-1">
            <h2 className="font-headline text-[22px] lg:text-[24px] font-semibold text-on-surface">
              {tHa("rulesSectionTitle")}
            </h2>
            <StatusBadge tone="neutral">{rules.length}</StatusBadge>
          </header>

          {rules.length === 0 ? (
            <Card tone="low" className="py-8 text-center flex flex-col items-center gap-2">
              <h3 className="font-headline text-[18px] font-semibold text-on-surface">
                {tHa("noRulesTitle")}
              </h3>
              <p className="text-[14px] text-on-surface-variant max-w-md">
                {tHa("noRulesBody")}
              </p>
            </Card>
          ) : (
            <div className="flex flex-col gap-3">
              {rules.map((rule) => {
                const dryRun = dryRunResults[rule.id];
                const isBusy = busyRuleId === rule.id;
                const isConfirmingDelete = confirmDeleteRuleId === rule.id;
                const callbackText =
                  rule.callback.type === "webhook" && rule.callback.webhook_id
                    ? tHa("callbackWebhook", { id: rule.callback.webhook_id })
                    : rule.callback.type === "service" &&
                        rule.callback.service_domain &&
                        rule.callback.service_name
                      ? tHa("callbackService", {
                          domain: rule.callback.service_domain,
                          service: rule.callback.service_name,
                        })
                      : tHa("callbackNone");

                return (
                  <Card key={rule.id} tone="default" className="flex flex-col gap-3">
                    <div className="flex flex-col sm:flex-row sm:items-start justify-between gap-3">
                      <div className="flex flex-col gap-1.5 min-w-0">
                        <div className="flex flex-wrap items-center gap-2">
                          {/* Render user-created rule name verbatim. */}
                          <h3 className="font-body text-[17px] font-semibold text-on-surface break-words">
                            {rule.name}
                          </h3>
                          <StatusBadge tone={rule.enabled ? "primary" : "neutral"} mono={false}>
                            {rule.enabled ? tCommon("enabled") : tCommon("disabled")}
                          </StatusBadge>
                        </div>

                        <div className="flex flex-wrap items-center gap-2 text-[13px] text-on-surface-variant">
                          <StatusBadge tone="tertiary">{rule.external_key}</StatusBadge>
                          <span>{tHa(`triggerAction.${rule.trigger_action}`)}</span>
                        </div>

                        <p className="font-body text-[14px] text-on-surface-variant break-words">
                          {rule.default_title}
                        </p>

                        <p className="font-mono text-[12px] text-on-surface-variant">
                          {tHa("callbackLabel")}: {callbackText}
                        </p>
                      </div>

                      <div className="flex flex-wrap items-center gap-2 shrink-0">
                        <Button
                          variant="secondary"
                          size="md"
                          disabled={isBusy}
                          onClick={() => void handleToggleEnabled(rule)}
                        >
                          {rule.enabled ? tCommon("disabled") : tCommon("enabled")}
                        </Button>
                        <Button
                          variant="secondary"
                          size="md"
                          disabled={isBusy}
                          onClick={() => void handleDryRun(rule)}
                        >
                          <Play className="w-4 h-4" aria-hidden="true" />
                          <span>
                            {isBusy ? tHa("testingDryRun") : tHa("testDryRunButton")}
                          </span>
                        </Button>
                        <Button
                          variant="secondary"
                          size="icon"
                          className="w-[44px] h-[44px]"
                          aria-label={tCommon("edit")}
                          disabled={isBusy}
                          onClick={() => {
                            setConfirmDeleteRuleId(null);
                            setEditingRule(rule);
                            setEditorOpen(true);
                          }}
                        >
                          <SlidersHorizontal className="w-4 h-4" aria-hidden="true" />
                        </Button>
                        <Button
                          variant="danger"
                          size="icon"
                          className="w-[44px] h-[44px]"
                          aria-label={tCommon("delete")}
                          disabled={isBusy}
                          onClick={() =>
                            setConfirmDeleteRuleId((prev) => (prev === rule.id ? null : rule.id))
                          }
                        >
                          <Trash2 className="w-4 h-4" aria-hidden="true" />
                        </Button>
                      </div>
                    </div>

                    {isConfirmingDelete ? (
                      <div
                        role="alert"
                        className="rounded-[12px] bg-error-container/70 border border-error/40 px-3.5 py-2.5 flex flex-wrap items-center justify-between gap-2.5 text-[14px]"
                      >
                        <span className="font-medium text-on-error-container">
                          {tHa("deleteRuleConfirm")}
                        </span>
                        <div className="flex items-center gap-2">
                          <Button
                            variant="secondary"
                            size="md"
                            disabled={isBusy}
                            onClick={() => setConfirmDeleteRuleId(null)}
                          >
                            {tCommon("cancel")}
                          </Button>
                          <Button
                            variant="danger"
                            size="md"
                            disabled={isBusy}
                            onClick={() => void handleDeleteRule(rule)}
                          >
                            {tHa("confirmDeleteButton")}
                          </Button>
                        </div>
                      </div>
                    ) : null}

                    {dryRun ? (
                      <div className="rounded-[12px] bg-surface-container-high border border-outline-variant px-3.5 py-2.5 flex flex-wrap items-center justify-between gap-2 text-[13px]">
                        <span className="font-mono text-primary">
                          {tHa("dryRunResultLabel", { prediction: dryRun.predicted_action })}
                        </span>
                        {dryRun.detail ? (
                          <span className="text-on-surface-variant">{dryRun.detail}</span>
                        ) : null}
                      </div>
                    ) : null}
                  </Card>
                );
              })}
            </div>
          )}
        </section>

        <aside className="flex flex-col gap-5">
          {/* Read-only integration boundary card: never exposes HA tokens or webhook secrets. */}
          <Card tone="low" className="flex flex-col gap-3">
            <div className="flex items-center gap-2.5">
              <ShieldCheck className="w-5 h-5 text-primary shrink-0" aria-hidden="true" />
              <h2 className="font-headline text-[20px] font-semibold text-on-surface">
                {tHa("integrationCardTitle")}
              </h2>
            </div>
            <p className="text-[14px] leading-5 text-on-surface-variant">
              {tHa("integrationCardNote")}
            </p>
            <div className="flex flex-col gap-1.5 pt-1">
              <span className="inline-flex items-center gap-1.5 text-[13px] font-semibold text-on-surface">
                <Bot className="w-4 h-4 text-primary" aria-hidden="true" />
                {tHa("mcpEndpointLabel")}
              </span>
              <div className="flex items-center gap-2">
                <code className="flex-1 truncate rounded-[12px] bg-surface-container px-3 py-2.5 border border-outline-variant font-mono text-[13px] text-on-surface">
                  {mcpEndpointUrl}
                </code>
                <Button variant="secondary" size="md" onClick={() => void handleCopyMcp()}>
                  {copiedMcp ? (
                    <Check className="w-4 h-4 text-primary" aria-hidden="true" />
                  ) : (
                    <Copy className="w-4 h-4" aria-hidden="true" />
                  )}
                  <span>{copiedMcp ? tCommon("copied") : tCommon("copy")}</span>
                </Button>
              </div>
            </div>
          </Card>

          <section className="flex flex-col gap-3">
            <header className="flex items-center justify-between px-1">
              <h2 className="inline-flex items-center gap-2 font-headline text-[20px] font-semibold text-on-surface">
                <Activity className="w-5 h-5 text-secondary" aria-hidden="true" />
                <span>{tHa("eventsSectionTitle")}</span>
              </h2>
              <StatusBadge tone="neutral">{events.length}</StatusBadge>
            </header>

            {events.length === 0 ? (
              <Card tone="low" className="py-6 text-center flex flex-col items-center gap-1.5">
                <h3 className="font-body text-[15px] font-semibold text-on-surface">
                  {tHa("noEventsTitle")}
                </h3>
                <p className="text-[13px] text-on-surface-variant">{tHa("noEventsBody")}</p>
              </Card>
            ) : (
              <div className="flex flex-col gap-2.5">
                {events.map((eventItem) => (
                  <Card key={eventItem.id} tone="low" className="p-3.5 flex flex-col gap-1.5">
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-mono text-[13px] font-medium text-on-surface truncate">
                        {eventItem.external_key}
                      </span>
                      <StatusBadge tone={outcomeTone(eventItem.outcome)} mono={false}>
                        {tHa(`outcome.${eventItem.outcome}`)}
                      </StatusBadge>
                    </div>
                    <div className="flex flex-wrap items-center justify-between gap-2 text-[12px] text-on-surface-variant font-mono">
                      <span>{eventItem.source}</span>
                      <span>{new Date(eventItem.received_at).toLocaleString()}</span>
                    </div>
                    {eventItem.detail ? (
                      <p className="text-[13px] text-on-surface-variant break-words">
                        {eventItem.detail}
                      </p>
                    ) : null}
                  </Card>
                ))}
              </div>
            )}
          </section>
        </aside>
      </div>

      <RuleEditorModal
        open={editorOpen}
        rule={editingRule}
        busy={isSavingModal}
        onClose={() => {
          setEditorOpen(false);
          setEditingRule(null);
        }}
        onCreate={handleCreateRule}
        onUpdate={handleUpdateRule}
      />
    </div>
  );
}
