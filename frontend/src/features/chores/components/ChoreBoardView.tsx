"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { useTranslations } from "next-intl";
import { Plus, RefreshCw, UserCheck } from "lucide-react";

import {
  archiveChore,
  completeChore,
  createChore,
  listChores,
  reopenChore,
  updateChore,
  type Chore,
  type ChoreCreate,
  type ChoreUpdate,
} from "@/features/chores/api/choresAdapter";
import {
  extractUniqueAssignees,
  groupChoresForBoard,
  partitionPersonalChores,
} from "@/features/chores/model/choreBuckets";
import { ChoreCard } from "@/features/chores/components/ChoreCard";
import { ChoreEditorModal } from "@/features/chores/components/ChoreEditorModal";
import { createBrowserApiClient } from "@/shared/api/client";
import { ApiClientError, type ApiErrorKind } from "@/shared/api/errors";
import { Button } from "@/shared/ui/Button";
import { Card } from "@/shared/ui/Card";
import { FilterChip, StatusBadge } from "@/shared/ui/Chip";
import { StatusBanner } from "@/shared/ui/StatusBanner";

export interface SerializedLoadError {
  kind: ApiErrorKind;
  message: string;
  code: string;
}

export interface ChoreBoardViewProps {
  initialChores: Chore[];
  initialError?: SerializedLoadError | null;
  initialUser?: string | null;
}

type ViewMode = "board" | "personal";
type MemberFilter = "__all__" | "__unassigned__" | string;

const BOARD_POLL_MS = 60_000;

export function ChoreBoardView({
  initialChores,
  initialError = null,
  initialUser = null,
}: ChoreBoardViewProps) {
  const tCommon = useTranslations("common");
  const tChores = useTranslations("chores");
  const tErrors = useTranslations("errors");

  const apiClient = useMemo(() => createBrowserApiClient(), []);

  const [chores, setChores] = useState<Chore[]>(initialChores);
  const [loadError, setLoadError] = useState<SerializedLoadError | null>(initialError);
  const [isRefreshing, setIsRefreshing] = useState(false);
  const [busyChoreId, setBusyChoreId] = useState<string | null>(null);

  const [viewMode, setViewMode] = useState<ViewMode>("board");
  const [memberFilter, setMemberFilter] = useState<MemberFilter>("__all__");
  const [personalIdentity, setPersonalIdentity] = useState<string>(initialUser ?? "");
  const [showCompleted, setShowCompleted] = useState(false);

  const [quickTitle, setQuickTitle] = useState("");
  const [quickAssignee, setQuickAssignee] = useState("");
  const [isQuickSubmitting, setIsQuickSubmitting] = useState(false);

  const [editorOpen, setEditorOpen] = useState(false);
  const [editingChore, setEditingChore] = useState<Chore | null>(null);
  const [isSavingModal, setIsSavingModal] = useState(false);

  const refreshChores = useCallback(async () => {
    setIsRefreshing(true);
    try {
      const response = await listChores(apiClient, { limit: 100 });
      setChores(response.items);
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

  // Gentle background polling keeps wall tablets fresh without interrupting open modals.
  useEffect(() => {
    const intervalId = window.setInterval(() => {
      if (document.visibilityState === "visible" && !editorOpen) {
        void refreshChores();
      }
    }, BOARD_POLL_MS);
    return () => window.clearInterval(intervalId);
  }, [editorOpen, refreshChores]);

  const knownAssignees = useMemo(() => extractUniqueAssignees(chores), [chores]);

  const filteredBoardChores = useMemo(() => {
    if (memberFilter === "__all__") {
      return chores;
    }
    if (memberFilter === "__unassigned__") {
      return chores.filter((item) => !item.assignee?.trim());
    }
    return chores.filter(
      (item) => item.assignee?.trim().toLowerCase() === memberFilter.toLowerCase(),
    );
  }, [chores, memberFilter]);

  const buckets = useMemo(() => groupChoresForBoard(filteredBoardChores), [filteredBoardChores]);
  const personalBuckets = useMemo(
    () => partitionPersonalChores(chores, personalIdentity),
    [chores, personalIdentity],
  );

  async function handleQuickAdd(event: React.FormEvent) {
    event.preventDefault();
    const trimmed = quickTitle.trim();
    if (!trimmed) {
      return;
    }
    setIsQuickSubmitting(true);
    try {
      const created = await createChore(apiClient, {
        title: trimmed,
        assignee: quickAssignee.trim() || null,
        priority: "medium",
      });
      setChores((prev) => [created, ...prev]);
      setQuickTitle("");
      setLoadError(null);
    } catch (err) {
      if (err instanceof ApiClientError) {
        setLoadError({ kind: err.kind, message: err.message, code: err.code });
      }
    } finally {
      setIsQuickSubmitting(false);
    }
  }

  async function handleComplete(chore: Chore) {
    setBusyChoreId(chore.id);
    try {
      const result = await completeChore(apiClient, chore.id);
      setChores((prev) => prev.map((item) => (item.id === chore.id ? result.chore : item)));
      setLoadError(null);
    } catch (err) {
      if (err instanceof ApiClientError) {
        setLoadError({ kind: err.kind, message: err.message, code: err.code });
      }
    } finally {
      setBusyChoreId(null);
    }
  }

  async function handleReopen(chore: Chore) {
    setBusyChoreId(chore.id);
    try {
      const updated = await reopenChore(apiClient, chore.id);
      setChores((prev) => prev.map((item) => (item.id === chore.id ? updated : item)));
      setLoadError(null);
    } catch (err) {
      if (err instanceof ApiClientError) {
        setLoadError({ kind: err.kind, message: err.message, code: err.code });
      }
    } finally {
      setBusyChoreId(null);
    }
  }

  async function handleCreateModal(payload: ChoreCreate) {
    setIsSavingModal(true);
    try {
      const created = await createChore(apiClient, payload);
      setChores((prev) => [created, ...prev]);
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

  async function handleUpdateModal(choreId: string, payload: ChoreUpdate) {
    setIsSavingModal(true);
    try {
      const updated = await updateChore(apiClient, choreId, payload);
      setChores((prev) => prev.map((item) => (item.id === choreId ? updated : item)));
      setEditorOpen(false);
      setEditingChore(null);
      setLoadError(null);
    } catch (err) {
      if (err instanceof ApiClientError) {
        setLoadError({ kind: err.kind, message: err.message, code: err.code });
      }
    } finally {
      setIsSavingModal(false);
    }
  }

  async function handleArchiveModal(choreId: string) {
    setIsSavingModal(true);
    try {
      await archiveChore(apiClient, choreId);
      setChores((prev) => prev.filter((item) => item.id !== choreId));
      setEditorOpen(false);
      setEditingChore(null);
      setLoadError(null);
    } catch (err) {
      if (err instanceof ApiClientError) {
        setLoadError({ kind: err.kind, message: err.message, code: err.code });
      }
    } finally {
      setIsSavingModal(false);
    }
  }

  function renderErrorBanner() {
    if (!loadError) {
      return null;
    }
    if (loadError.kind === "auth") {
      return (
        <StatusBanner
          tone="error"
          icon="auth"
          title={tErrors("authRequiredTitle")}
          body={tErrors("authRequiredBody")}
          detail={loadError.code}
          retryLabel={tCommon("retry")}
          onRetry={() => void refreshChores()}
        />
      );
    }
    if (loadError.kind === "database_unavailable") {
      return (
        <StatusBanner
          tone="warning"
          icon="offline"
          title={tErrors("databaseUnavailableTitle")}
          body={tErrors("databaseUnavailableBody")}
          retryLabel={tCommon("retry")}
          onRetry={() => void refreshChores()}
        />
      );
    }
    return (
      <StatusBanner
        tone="warning"
        icon={loadError.kind === "network" || loadError.kind === "timeout" ? "offline" : "warning"}
        title={tErrors("backendUnavailableTitle")}
        body={tErrors("backendUnavailableBody")}
        detail={loadError.message}
        retryLabel={tCommon("retry")}
        onRetry={() => void refreshChores()}
      />
    );
  }

  return (
    <div className="flex flex-col gap-5 lg:gap-6">
      <section className="flex flex-col lg:flex-row lg:items-end justify-between gap-4">
        <div className="flex flex-col gap-1">
          <h1 className="font-headline text-[28px] lg:text-[40px] font-bold leading-[34px] lg:leading-[46px] tracking-[-0.25px] lg:tracking-[-0.5px] text-on-surface">
            {viewMode === "board" ? tChores("boardTitle") : tChores("personalTitle")}
          </h1>
          <p className="font-body text-[14px] lg:text-[16px] text-on-surface-variant">
            {viewMode === "board" ? tChores("boardSubtitle") : tChores("personalSubtitle")}
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          <div className="inline-flex rounded-full bg-surface-container-low p-1 border border-outline-variant">
            <button
              type="button"
              onClick={() => setViewMode("board")}
              className={[
                "min-h-[40px] px-4 rounded-full text-[14px] font-semibold cursor-pointer transition-colors duration-150 ease-out",
                viewMode === "board"
                  ? "bg-primary text-on-primary"
                  : "text-on-surface-variant hover:text-on-surface",
              ].join(" ")}
            >
              {tChores("viewBoard")}
            </button>
            <button
              type="button"
              onClick={() => setViewMode("personal")}
              className={[
                "inline-flex items-center gap-1.5 min-h-[40px] px-4 rounded-full text-[14px] font-semibold cursor-pointer transition-colors duration-150 ease-out",
                viewMode === "personal"
                  ? "bg-primary text-on-primary"
                  : "text-on-surface-variant hover:text-on-surface",
              ].join(" ")}
            >
              <UserCheck className="w-4 h-4" aria-hidden="true" />
              <span>{tChores("viewPersonal")}</span>
            </button>
          </div>

          <Button
            variant="secondary"
            size="icon"
            aria-label={tCommon("refresh")}
            disabled={isRefreshing}
            onClick={() => void refreshChores()}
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
              setEditingChore(null);
              setEditorOpen(true);
            }}
          >
            <Plus className="w-5 h-5" aria-hidden="true" />
            <span>{tChores("newChore")}</span>
          </Button>
        </div>
      </section>

      {renderErrorBanner()}

      <form
        onSubmit={(event) => void handleQuickAdd(event)}
        className="flex flex-col sm:flex-row items-stretch sm:items-center gap-2.5 rounded-[20px] bg-surface-container-low border border-outline-variant p-3 lg:p-4"
      >
        <input
          type="text"
          value={quickTitle}
          onChange={(event) => setQuickTitle(event.target.value)}
          placeholder={tChores("quickAddPlaceholder")}
          maxLength={200}
          className="flex-1 min-h-[48px] lg:min-h-[52px] px-4 rounded-[14px] bg-surface-container text-on-surface placeholder:text-on-surface-variant border border-outline-variant focus:border-primary focus:outline-none text-[15px]"
        />
        <input
          type="text"
          list="quick-add-assignees"
          value={quickAssignee}
          onChange={(event) => setQuickAssignee(event.target.value)}
          aria-label={tChores("quickAddAssigneeLabel")}
          placeholder={tChores("form.assigneePlaceholder")}
          maxLength={100}
          className="sm:w-44 min-h-[48px] lg:min-h-[52px] px-3.5 rounded-[14px] bg-surface-container text-on-surface placeholder:text-on-surface-variant border border-outline-variant focus:border-primary focus:outline-none text-[14px]"
        />
        <datalist id="quick-add-assignees">
          {knownAssignees.map((member) => (
            <option key={member} value={member} />
          ))}
        </datalist>
        <Button
          type="submit"
          variant="primary"
          size="lg"
          disabled={isQuickSubmitting || !quickTitle.trim()}
        >
          <Plus className="w-5 h-5" aria-hidden="true" />
          <span>{tChores("quickAddButton")}</span>
        </Button>
      </form>

      {viewMode === "board" ? (
        <>
          <div
            role="group"
            aria-label={tChores("filters.memberFilterLabel")}
            className="flex items-center gap-2 overflow-x-auto pb-1"
          >
            <FilterChip
              selected={memberFilter === "__all__"}
              onClick={() => setMemberFilter("__all__")}
            >
              {tChores("filters.allMembers")} ({chores.filter((c) => c.status === "open").length})
            </FilterChip>
            <FilterChip
              selected={memberFilter === "__unassigned__"}
              onClick={() => setMemberFilter("__unassigned__")}
            >
              {tChores("filters.unassigned")}
            </FilterChip>
            {knownAssignees.map((member) => (
              <FilterChip
                key={member}
                selected={memberFilter === member}
                onClick={() => setMemberFilter(member)}
              >
                {member}
              </FilterChip>
            ))}

            {buckets.completed.length > 0 ? (
              <button
                type="button"
                onClick={() => setShowCompleted((prev) => !prev)}
                className="ml-auto inline-flex items-center min-h-[44px] px-3.5 rounded-full text-[13px] font-medium text-on-surface-variant hover:text-on-surface cursor-pointer whitespace-nowrap"
              >
                {showCompleted
                  ? tChores("filters.hideCompleted")
                  : `${tChores("filters.showCompleted")} (${buckets.completed.length})`}
              </button>
            ) : null}
          </div>

          {buckets.overdueAndToday.length === 0 && buckets.thisWeekAndUpcoming.length === 0 ? (
            <Card tone="low" className="text-center py-10 flex flex-col items-center gap-2">
              <h2 className="font-headline text-[20px] font-semibold text-on-surface">
                {tChores("empty.boardTitle")}
              </h2>
              <p className="text-[14px] text-on-surface-variant max-w-md">
                {tChores("empty.boardBody")}
              </p>
            </Card>
          ) : (
            <>
              {/* Wall Tablet layout (>= 1024px): 60% Overdue & Today, 40% This Week & Upcoming */}
              <div className="hidden lg:grid lg:grid-cols-[minmax(0,3fr)_minmax(0,2fr)] gap-5 items-start">
                <section className="flex flex-col gap-3">
                  <header className="flex items-center justify-between gap-2 px-1">
                    <h2 className="font-headline text-[24px] font-semibold text-on-surface">
                      {tChores("buckets.overdueAndToday")}
                    </h2>
                    <StatusBadge tone={buckets.overdue.length > 0 ? "error" : "secondary"}>
                      {buckets.overdueAndToday.length}
                    </StatusBadge>
                  </header>

                  {buckets.overdueAndToday.length === 0 ? (
                    <Card tone="low" className="py-6 text-on-surface-variant text-[14px]">
                      {tChores("empty.bucketEmpty")}
                    </Card>
                  ) : (
                    <div className="flex flex-col gap-3">
                      {buckets.overdueAndToday.map((chore) => (
                        <ChoreCard
                          key={chore.id}
                          chore={chore}
                          busy={busyChoreId === chore.id}
                          onComplete={(item) => void handleComplete(item)}
                          onReopen={(item) => void handleReopen(item)}
                          onEdit={(item) => {
                            setEditingChore(item);
                            setEditorOpen(true);
                          }}
                        />
                      ))}
                    </div>
                  )}
                </section>

                <section className="flex flex-col gap-3">
                  <header className="flex items-center justify-between gap-2 px-1">
                    <h2 className="font-headline text-[24px] font-semibold text-on-surface">
                      {tChores("buckets.thisWeekAndUpcoming")}
                    </h2>
                    <StatusBadge tone="neutral">
                      {buckets.thisWeekAndUpcoming.length}
                    </StatusBadge>
                  </header>

                  {buckets.thisWeekAndUpcoming.length === 0 ? (
                    <Card tone="low" className="py-6 text-on-surface-variant text-[14px]">
                      {tChores("empty.bucketEmpty")}
                    </Card>
                  ) : (
                    <div className="flex flex-col gap-3">
                      {buckets.thisWeekAndUpcoming.map((chore) => (
                        <ChoreCard
                          key={chore.id}
                          chore={chore}
                          compact
                          busy={busyChoreId === chore.id}
                          onComplete={(item) => void handleComplete(item)}
                          onReopen={(item) => void handleReopen(item)}
                          onEdit={(item) => {
                            setEditingChore(item);
                            setEditorOpen(true);
                          }}
                        />
                      ))}
                    </div>
                  )}
                </section>
              </div>

              {/* Mobile layout (< 1024px): single-column compact grouped list */}
              <div className="flex flex-col gap-5 lg:hidden">
                {(
                  [
                    ["overdue", buckets.overdue, "error"],
                    ["today", buckets.today, "secondary"],
                    ["thisWeek", buckets.thisWeek, "neutral"],
                    ["laterAndUnscheduled", buckets.later, "neutral"],
                  ] as const
                ).map(([bucketKey, items, tone]) =>
                  items.length > 0 ? (
                    <section key={bucketKey} className="flex flex-col gap-2.5">
                      <header className="flex items-center justify-between px-1">
                        <h2 className="font-headline text-[20px] font-semibold text-on-surface">
                          {tChores(`buckets.${bucketKey}`)}
                        </h2>
                        <StatusBadge tone={tone}>{items.length}</StatusBadge>
                      </header>
                      <div className="flex flex-col gap-2.5">
                        {items.map((chore) => (
                          <ChoreCard
                            key={chore.id}
                            chore={chore}
                            compact
                            busy={busyChoreId === chore.id}
                            onComplete={(item) => void handleComplete(item)}
                            onReopen={(item) => void handleReopen(item)}
                            onEdit={(item) => {
                              setEditingChore(item);
                              setEditorOpen(true);
                            }}
                          />
                        ))}
                      </div>
                    </section>
                  ) : null,
                )}
              </div>
            </>
          )}

          {showCompleted && buckets.completed.length > 0 ? (
            <section className="flex flex-col gap-3 pt-2 border-t border-outline-variant">
              <header className="flex items-center justify-between px-1">
                <h2 className="font-headline text-[20px] font-semibold text-on-surface-variant">
                  {tChores("buckets.completed")}
                </h2>
                <StatusBadge tone="neutral">{buckets.completed.length}</StatusBadge>
              </header>
              <div className="grid grid-cols-1 lg:grid-cols-2 gap-3">
                {buckets.completed.map((chore) => (
                  <ChoreCard
                    key={chore.id}
                    chore={chore}
                    compact
                    busy={busyChoreId === chore.id}
                    onComplete={(item) => void handleComplete(item)}
                    onReopen={(item) => void handleReopen(item)}
                    onEdit={(item) => {
                      setEditingChore(item);
                      setEditorOpen(true);
                    }}
                  />
                ))}
              </div>
            </section>
          ) : null}
        </>
      ) : (
        <section className="flex flex-col gap-5">
          <div className="flex flex-wrap items-center gap-2.5 rounded-[16px] bg-surface-container-low border border-outline-variant p-3.5">
            <label className="flex items-center gap-2.5 flex-1 min-w-[220px]">
              <span className="text-[14px] font-semibold text-on-surface whitespace-nowrap">
                {tChores("filters.personalIdentityLabel")}:
              </span>
              <input
                type="text"
                value={personalIdentity}
                onChange={(event) => setPersonalIdentity(event.target.value)}
                placeholder={tChores("filters.personalIdentityPlaceholder")}
                className="flex-1 min-h-[44px] px-3.5 rounded-[12px] bg-surface-container text-on-surface border border-outline-variant focus:border-primary focus:outline-none text-[14px]"
              />
            </label>
            {knownAssignees.length > 0 ? (
              <div className="flex flex-wrap items-center gap-2">
                {knownAssignees.map((member) => (
                  <FilterChip
                    key={member}
                    selected={personalIdentity.toLowerCase() === member.toLowerCase()}
                    onClick={() => setPersonalIdentity(member)}
                  >
                    {member}
                  </FilterChip>
                ))}
              </div>
            ) : null}
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-2 gap-5 items-start">
            <div className="flex flex-col gap-3">
              <header className="flex items-center justify-between px-1">
                <h2 className="font-headline text-[22px] font-semibold text-on-surface">
                  {tChores("filters.assignedToMe")}
                </h2>
                <StatusBadge tone="primary">{personalBuckets.assignedToMe.length}</StatusBadge>
              </header>
              {personalBuckets.assignedToMe.length === 0 ? (
                <Card tone="low" className="py-6 text-on-surface-variant text-[14px]">
                  {tChores("empty.personalEmptyBody")}
                </Card>
              ) : (
                <div className="flex flex-col gap-3">
                  {personalBuckets.assignedToMe.map((chore) => (
                    <ChoreCard
                      key={chore.id}
                      chore={chore}
                      busy={busyChoreId === chore.id}
                      onComplete={(item) => void handleComplete(item)}
                      onReopen={(item) => void handleReopen(item)}
                      onEdit={(item) => {
                        setEditingChore(item);
                        setEditorOpen(true);
                      }}
                    />
                  ))}
                </div>
              )}
            </div>

            <div className="flex flex-col gap-3">
              <header className="flex items-center justify-between px-1">
                <h2 className="font-headline text-[22px] font-semibold text-on-surface">
                  {tChores("filters.householdOpen")}
                </h2>
                <StatusBadge tone="neutral">{personalBuckets.householdOpen.length}</StatusBadge>
              </header>
              {personalBuckets.householdOpen.length === 0 ? (
                <Card tone="low" className="py-6 text-on-surface-variant text-[14px]">
                  {tChores("empty.bucketEmpty")}
                </Card>
              ) : (
                <div className="flex flex-col gap-3">
                  {personalBuckets.householdOpen.map((chore) => (
                    <ChoreCard
                      key={chore.id}
                      chore={chore}
                      compact
                      busy={busyChoreId === chore.id}
                      onComplete={(item) => void handleComplete(item)}
                      onReopen={(item) => void handleReopen(item)}
                      onEdit={(item) => {
                        setEditingChore(item);
                        setEditorOpen(true);
                      }}
                    />
                  ))}
                </div>
              )}
            </div>
          </div>
        </section>
      )}

      <ChoreEditorModal
        open={editorOpen}
        chore={editingChore}
        knownAssignees={knownAssignees}
        busy={isSavingModal}
        onClose={() => {
          setEditorOpen(false);
          setEditingChore(null);
        }}
        onCreate={handleCreateModal}
        onUpdate={handleUpdateModal}
        onArchive={handleArchiveModal}
      />
    </div>
  );
}
