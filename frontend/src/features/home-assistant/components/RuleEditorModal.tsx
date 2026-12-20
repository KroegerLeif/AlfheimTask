"use client";

import { useEffect, useState } from "react";
import { useTranslations } from "next-intl";

import type { ChorePriority } from "@/features/chores/api/choresAdapter";
import type {
  AutomationRule,
  AutomationRuleCreate,
  AutomationRuleUpdate,
  CallbackType,
  OutboundCallbackInput,
  TriggerAction,
} from "@/features/home-assistant/api/homeAssistantAdapter";
import { Button } from "@/shared/ui/Button";
import { FilterChip } from "@/shared/ui/Chip";
import { Modal } from "@/shared/ui/Modal";

export interface RuleEditorModalProps {
  open: boolean;
  rule: AutomationRule | null;
  busy?: boolean;
  onClose: () => void;
  onCreate: (payload: AutomationRuleCreate) => Promise<void>;
  onUpdate: (ruleId: string, payload: AutomationRuleUpdate) => Promise<void>;
}

const PRIORITIES: readonly ChorePriority[] = ["low", "medium", "high"];
const TRIGGER_ACTIONS: readonly TriggerAction[] = ["ensure_open", "reopen_only"];
const CALLBACK_TYPES: readonly CallbackType[] = ["none", "webhook", "service"];

export function RuleEditorModal({
  open,
  rule,
  busy = false,
  onClose,
  onCreate,
  onUpdate,
}: RuleEditorModalProps) {
  const tCommon = useTranslations("common");
  const tChores = useTranslations("chores");
  const tHa = useTranslations("homeAssistant");

  const [name, setName] = useState("");
  const [externalKey, setExternalKey] = useState("");
  const [defaultTitle, setDefaultTitle] = useState("");
  const [triggerAction, setTriggerAction] = useState<TriggerAction>("ensure_open");
  const [priority, setPriority] = useState<ChorePriority>("medium");
  const [assignee, setAssignee] = useState("");
  const [dueOffset, setDueOffset] = useState("");
  const [enabled, setEnabled] = useState(true);
  const [callbackType, setCallbackType] = useState<CallbackType>("none");
  const [webhookId, setWebhookId] = useState("");
  const [serviceDomain, setServiceDomain] = useState("");
  const [serviceName, setServiceName] = useState("");
  const [validationError, setValidationError] = useState<string | null>(null);

  useEffect(() => {
    if (!open) {
      return;
    }
    setValidationError(null);
    if (rule) {
      setName(rule.name);
      setExternalKey(rule.external_key);
      setDefaultTitle(rule.default_title);
      setTriggerAction(rule.trigger_action);
      setPriority(rule.default_priority);
      setAssignee(rule.default_assignee ?? "");
      setDueOffset(
        rule.default_due_offset_minutes !== null
          ? String(rule.default_due_offset_minutes)
          : "",
      );
      setEnabled(rule.enabled);
      setCallbackType(rule.callback.type);
      setWebhookId(rule.callback.webhook_id ?? "");
      setServiceDomain(rule.callback.service_domain ?? "");
      setServiceName(rule.callback.service_name ?? "");
    } else {
      setName("");
      setExternalKey("");
      setDefaultTitle("");
      setTriggerAction("ensure_open");
      setPriority("medium");
      setAssignee("");
      setDueOffset("");
      setEnabled(true);
      setCallbackType("none");
      setWebhookId("");
      setServiceDomain("");
      setServiceName("");
    }
  }, [open, rule]);

  async function handleSubmit(event: React.FormEvent) {
    event.preventDefault();
    const trimmedName = name.trim();
    const trimmedKey = externalKey.trim().toLowerCase();
    const trimmedTitle = defaultTitle.trim();

    if (!trimmedName || !trimmedKey || !trimmedTitle) {
      setValidationError(tHa("form.requiredFieldsError"));
      return;
    }

    const parsedDueOffset = dueOffset.trim()
      ? Math.max(0, Number.parseInt(dueOffset, 10) || 0)
      : null;

    let callback: OutboundCallbackInput = { type: "none" };
    if (callbackType === "webhook") {
      callback = {
        type: "webhook",
        webhook_id: webhookId.trim() || null,
      };
    } else if (callbackType === "service") {
      callback = {
        type: "service",
        service_domain: serviceDomain.trim() || null,
        service_name: serviceName.trim() || null,
      };
    }

    setValidationError(null);
    if (rule) {
      await onUpdate(rule.id, {
        name: trimmedName,
        external_key: trimmedKey,
        default_title: trimmedTitle,
        trigger_action: triggerAction,
        default_priority: priority,
        default_assignee: assignee.trim() || null,
        default_due_offset_minutes: parsedDueOffset,
        enabled,
        callback,
      });
    } else {
      await onCreate({
        name: trimmedName,
        external_key: trimmedKey,
        default_title: trimmedTitle,
        trigger_action: triggerAction,
        default_priority: priority,
        default_assignee: assignee.trim() || null,
        default_due_offset_minutes: parsedDueOffset,
        enabled,
        callback,
      });
    }
  }

  return (
    <Modal
      open={open}
      title={rule ? tHa("editRuleTitle") : tHa("createRuleTitle")}
      closeLabel={tCommon("close")}
      onClose={onClose}
      footer={
        <>
          <Button variant="secondary" size="md" disabled={busy} onClick={onClose}>
            {tCommon("cancel")}
          </Button>
          <Button
            variant="primary"
            size="md"
            type="submit"
            form="ha-rule-editor-form"
            disabled={busy}
          >
            {tCommon("save")}
          </Button>
        </>
      }
    >
      <form
        id="ha-rule-editor-form"
        onSubmit={(event) => void handleSubmit(event)}
        className="flex flex-col gap-4"
      >
        {validationError ? (
          <p role="alert" className="rounded-[12px] bg-error-container text-on-error-container px-3.5 py-2.5 text-[14px]">
            {validationError}
          </p>
        ) : null}

        <label className="flex flex-col gap-1.5">
          <span className="text-[14px] font-semibold text-on-surface">
            {tHa("form.nameLabel")}
          </span>
          <input
            type="text"
            value={name}
            onChange={(event) => setName(event.target.value)}
            placeholder={tHa("form.namePlaceholder")}
            maxLength={120}
            required
            className="min-h-[48px] px-4 rounded-[14px] bg-surface-container text-on-surface border border-outline-variant focus:border-primary focus:outline-none text-[15px]"
          />
        </label>

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
          <label className="flex flex-col gap-1.5">
            <span className="text-[14px] font-semibold text-on-surface">
              {tHa("form.externalKeyLabel")}
            </span>
            <input
              type="text"
              value={externalKey}
              onChange={(event) => setExternalKey(event.target.value)}
              placeholder={tHa("form.externalKeyPlaceholder")}
              maxLength={128}
              required
              className="min-h-[48px] px-4 rounded-[14px] bg-surface-container text-on-surface border border-outline-variant focus:border-primary focus:outline-none font-mono text-[14px]"
            />
          </label>

          <label className="flex flex-col gap-1.5">
            <span className="text-[14px] font-semibold text-on-surface">
              {tHa("form.defaultTitleLabel")}
            </span>
            <input
              type="text"
              value={defaultTitle}
              onChange={(event) => setDefaultTitle(event.target.value)}
              placeholder={tHa("form.defaultTitlePlaceholder")}
              maxLength={200}
              required
              className="min-h-[48px] px-4 rounded-[14px] bg-surface-container text-on-surface border border-outline-variant focus:border-primary focus:outline-none text-[15px]"
            />
          </label>
        </div>

        <fieldset className="flex flex-col gap-2">
          <legend className="text-[14px] font-semibold text-on-surface mb-1">
            {tHa("form.triggerActionLabel")}
          </legend>
          <div className="flex flex-wrap gap-2">
            {TRIGGER_ACTIONS.map((action) => (
              <FilterChip
                key={action}
                selected={triggerAction === action}
                onClick={() => setTriggerAction(action)}
              >
                {tHa(`triggerAction.${action}`)}
              </FilterChip>
            ))}
          </div>
        </fieldset>

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
          <label className="flex flex-col gap-1.5">
            <span className="text-[14px] font-semibold text-on-surface">
              {tHa("form.assigneeLabel")}
            </span>
            <input
              type="text"
              value={assignee}
              onChange={(event) => setAssignee(event.target.value)}
              placeholder={tChores("form.assigneePlaceholder")}
              maxLength={100}
              className="min-h-[48px] px-4 rounded-[14px] bg-surface-container text-on-surface border border-outline-variant focus:border-primary focus:outline-none text-[15px]"
            />
          </label>

          <label className="flex flex-col gap-1.5">
            <span className="text-[14px] font-semibold text-on-surface">
              {tHa("form.dueOffsetLabel")}
            </span>
            <input
              type="number"
              min={0}
              value={dueOffset}
              onChange={(event) => setDueOffset(event.target.value)}
              className="min-h-[48px] px-4 rounded-[14px] bg-surface-container text-on-surface border border-outline-variant focus:border-primary focus:outline-none font-mono text-[14px]"
            />
          </label>
        </div>

        <fieldset className="flex flex-col gap-2">
          <legend className="text-[14px] font-semibold text-on-surface mb-1">
            {tHa("form.priorityLabel")}
          </legend>
          <div className="flex flex-wrap gap-2">
            {PRIORITIES.map((item) => (
              <FilterChip
                key={item}
                selected={priority === item}
                onClick={() => setPriority(item)}
              >
                {tChores(`priority.${item}`)}
              </FilterChip>
            ))}
          </div>
        </fieldset>

        <fieldset className="flex flex-col gap-3 rounded-[16px] bg-surface-container p-4 border border-outline-variant">
          <legend className="text-[14px] font-semibold text-on-surface px-1">
            {tHa("form.callbackTypeLabel")}
          </legend>

          <div className="flex flex-wrap gap-2">
            {CALLBACK_TYPES.map((typeOption) => (
              <FilterChip
                key={typeOption}
                selected={callbackType === typeOption}
                onClick={() => setCallbackType(typeOption)}
              >
                {typeOption === "none"
                  ? tCommon("none")
                  : typeOption === "webhook"
                    ? "Webhook"
                    : "Service"}
              </FilterChip>
            ))}
          </div>

          {callbackType === "webhook" ? (
            <label className="flex flex-col gap-1.5">
              <span className="text-[14px] font-medium text-on-surface-variant">
                {tHa("form.callbackWebhookIdLabel")}
              </span>
              <input
                type="text"
                value={webhookId}
                onChange={(event) => setWebhookId(event.target.value)}
                maxLength={128}
                className="min-h-[44px] px-3.5 rounded-[12px] bg-surface-container-low text-on-surface border border-outline-variant font-mono text-[14px]"
              />
            </label>
          ) : null}

          {callbackType === "service" ? (
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <label className="flex flex-col gap-1.5">
                <span className="text-[14px] font-medium text-on-surface-variant">
                  {tHa("form.callbackServiceDomainLabel")}
                </span>
                <input
                  type="text"
                  value={serviceDomain}
                  onChange={(event) => setServiceDomain(event.target.value)}
                  placeholder="notify"
                  maxLength={64}
                  className="min-h-[44px] px-3.5 rounded-[12px] bg-surface-container-low text-on-surface border border-outline-variant font-mono text-[14px]"
                />
              </label>
              <label className="flex flex-col gap-1.5">
                <span className="text-[14px] font-medium text-on-surface-variant">
                  {tHa("form.callbackServiceNameLabel")}
                </span>
                <input
                  type="text"
                  value={serviceName}
                  onChange={(event) => setServiceName(event.target.value)}
                  placeholder="mobile_app"
                  maxLength={64}
                  className="min-h-[44px] px-3.5 rounded-[12px] bg-surface-container-low text-on-surface border border-outline-variant font-mono text-[14px]"
                />
              </label>
            </div>
          ) : null}
        </fieldset>

        <label className="inline-flex items-center gap-3 min-h-[44px] cursor-pointer">
          <input
            type="checkbox"
            checked={enabled}
            onChange={(event) => setEnabled(event.target.checked)}
            className="w-5 h-5 accent-primary rounded"
          />
          <span className="text-[15px] font-medium text-on-surface">
            {tHa("form.enabledLabel")}
          </span>
        </label>
      </form>
    </Modal>
  );
}
