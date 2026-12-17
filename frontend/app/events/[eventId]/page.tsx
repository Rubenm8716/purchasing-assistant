"use client";

import { Suspense, useEffect, useState, useRef } from "react";
import { useParams, useRouter } from "next/navigation";
import Link from "next/link";

import { useAuth } from "../../../context/AuthContext";

import InventoryPhoto from "../../../components/InventoryPhoto";

type EventStatus = "draft" | "active" | "completed" | "cancelled";

type EventDetails = {
    id: string;
    name: string;
    description: string | null;
    location: string | null;
    delivery_date: string | null;
    event_date: string | null;
    pickup_date: string | null;
    instructions: string | null;
    status: EventStatus;
    created_by: string;
    created_by_name: string;
    created_at: string;
    updated_at: string;
    item_count: number;
};

type EventItem = {
    id: string;
    inventory_item_id: string;
    name: string;
    colors: string | null;
    size: string | null;
    description: string | null;
    quantity: number;
    notes: string | null;
    preview_photo_id: string | null;
    added_by_name: string;
    updated_by_name: string;
    created_at: string;
    updated_at: string;
};

type EventItemsResponse = {
    event_id: string;
    total_items: number;
    total_quantity: number;
    items: EventItem[];
};

type EventItemUpdate = {
    quantity?: number;
    notes?: string | null;
};

type EventActivity = {
    id: string;
    event_id: string;
    user_id: number;
    performed_by: string;
    action: string;
    inventory_item_id: string | null;
    item_name: string | null;
    previous_values: Record<string, unknown> | null;
    new_values: Record<string, unknown> | null;
    created_at: string;
};

type EventActivityResponse = {
    event_id: string;
    total: number;
    limit: number;
    offset: number;
    activity: EventActivity[];
};

// Warehouse pull sheet types
type PullSheet = {
    id: string;
    event_id: string;
    revision_number: number;
    event_name: string;
    event_description: string | null;
    event_location: string | null;
    delivery_date: string | null;
    event_date: string | null;
    pickup_date: string | null;
    instructions: string | null;
    finalized_by: string;
    finalized_by_name: string;
    finalized_at: string;
};

// Warehouse pull sheet revision history types
type PullSheetRevision = PullSheet & {
    total_items: number;
    total_quantity: number;
};

type PullSheetHistoryResponse = {
    event_id: string;
    total_revisions: number;
    pull_sheets: PullSheetRevision[];
};

const ACTIVITY_PAGE_SIZE = 10;

const STATUS_STYLES: Record<EventStatus, string> = {
    draft: "bg-zinc-800 text-gray-300",
    active: "bg-green-950 text-green-400",
    completed: "bg-blue-950 text-blue-400",
    cancelled: "bg-red-950 text-red-400",
};

function formatDate(date: string | null) {
    if (!date) return "Not scheduled";

    return new Date(`${date}T00:00:00`).toLocaleDateString(
        "en-US",
        {
            month: "short",
            day: "numeric",
            year: "numeric",
        }
    );
}

function formatTimestamp(timestamp: string) {
    return new Date(timestamp).toLocaleString("en-US", {
        month: "short",
        day: "numeric",
        year: "numeric",
        hour: "numeric",
        minute: "2-digit",
        timeZone: "America/Chicago",
    });
}

// Format activity titles
function getActivityTitle(action: string): string {
    switch (action) {
        case "event_created":
            return "Event Created";

        case "event_updated":
            return "Event Information Updated";

        case "item_added":
            return "Inventory Item Added";

        case "item_updated":
            return "Inventory Item Updated";

        case "item_removed":
            return "Inventory Item Removed";

        case "cart_finalized":
            return "Cart Assigned to Event";

        case "pull_sheet_finalized":
            return "Pull Sheet Finalized";

        default:
            return "Event Activity";
    }
}

// Format individual activity values
function formatActivityValue(value: unknown): string {
    if (value === undefined) {
        return "Unknown";
    }

    if (value === null || value === "") {
        return "Not specified";
    }

    if (typeof value === "object") {
        return JSON.stringify(value);
    }

    return String(value);
}

// Format readable activity descriptions
function getActivityDescription(entry: EventActivity): string {
    const actor = entry.performed_by || "Unknown user";
    const itemName = entry.item_name || "an inventory item";

    const previous = entry.previous_values ?? {};
    const current = entry.new_values ?? {};

    switch (entry.action) {

        case "event_created":
            return `${actor} created this event.`;

        case "event_updated":
            return `${actor} updated the event information.`;

        case "item_added":
            return typeof current.quantity === "number"
                ? `${actor} added ${itemName} (Qty: ${current.quantity}) to this event.`
                : `${actor} added ${itemName} to this event.`;

        case "item_updated": {
            const changes: string[] = [];

            if ("quantity" in current) {
                changes.push(
                    `Quantity: ${formatActivityValue(previous.quantity)} → ${formatActivityValue(current.quantity)}`
                );
            }

            if ("notes" in current) {
                changes.push(
                    current.notes === null || current.notes === ""
                        ? "Item notes cleared."
                        : "Item notes updated."
                );
            }

            return [
                `${actor} updated ${itemName}.`,
                ...changes
            ].join("\n");
        }

        case "item_removed":
            return typeof previous.quantity === "number"
                ? `${actor} removed ${itemName} (Qty: ${previous.quantity}) from this event.`
                : `${actor} removed ${itemName} from this event.`;

        case "cart_finalized":
            return `${actor} transferred inventory from their cart to this event.`;

        case "pull_sheet_finalized":
            return typeof current.revision_number === "number"
                ? `${actor} finalized pull sheet revision ${current.revision_number}.`
                : `${actor} finalized a warehouse pull sheet.`;

        default:
            return `${actor} performed an event action.`;
    }
}

// Format activity field labels
function formatActivityField(field: string): string {
    return field
        .replace(/_/g, " ")
        .replace(/\b\w/g, (character) => character.toUpperCase());
}

function EventDetailsContent() {
    const { user, loading: authLoading } = useAuth();
    const router = useRouter();
    const { eventId } = useParams<{ eventId: string }>();

    // Event state
    const [event, setEvent] = useState<EventDetails | null>(null);
    const [loading, setLoading] = useState(true);
    const [error, setError] = useState("");
    const [refreshKey, setRefreshKey] = useState(0);

    // Assigned inventory state
    const [eventItems, setEventItems] =
        useState<EventItem[]>([]);

    const [totalQuantity, setTotalQuantity] = useState(0);

    const [itemsLoading, setItemsLoading] = useState(true);
    const [itemsError, setItemsError] = useState("");
    const [itemsRefreshKey, setItemsRefreshKey] = useState(0);

    // Event activity state
    const [activity, setActivity] = useState<EventActivity[]>([]);
    const [activityTotal, setActivityTotal] = useState(0);
    const [activityOffset, setActivityOffset] = useState(0);
    const [activityLoading, setActivityLoading] = useState(true);
    const [activityError, setActivityError] = useState("");
    const [activityRefreshKey, setActivityRefreshKey] = useState(0);

    const [finalizingPullSheet, setFinalizingPullSheet] =
        useState(false);

    const [pullSheetError, setPullSheetError] =
        useState("");

    const [downloadingPullSheet, setDownloadingPullSheet] =
        useState(false);

    const finalizingPullSheetRef = useRef(false);

    // Warehouse pull sheet revision history state
    const [pullSheetHistory, setPullSheetHistory] =
        useState<PullSheetRevision[]>([]);

    const [pullSheetHistoryLoading, setPullSheetHistoryLoading] =
        useState(true);

    const [pullSheetHistoryError, setPullSheetHistoryError] =
        useState("");

    const [pullSheetHistoryRefreshKey, setPullSheetHistoryRefreshKey] =
        useState(0);

    // Assigned inventory mutation state
    const [updatingItemId, setUpdatingItemId] =
        useState<string | null>(null);

    const [mutationError, setMutationError] = useState("");

    // Item notes editing state
    const [editingNotesItemId, setEditingNotesItemId] = useState<string | null>(null);
    const [notesDraft, setNotesDraft] = useState("");

    const mutationInProgressRef = useRef(false);

    const canModifyItems =
        event?.status === "draft" ||
        event?.status === "active";    

    // Verify authentication
    useEffect(() => {
        if (authLoading) return;

        if (!user) {
            router.replace("/login");
        } else if (user.must_change_password) {
            router.replace("/change-password");
        }
    }, [authLoading, user, router]);

    // Retrieve event information
    useEffect(() => {
        if (
            authLoading ||
            !user ||
            user.must_change_password ||
            !eventId
        ) {
            return;
        }

        const controller = new AbortController();

        async function loadEvent() {
            try {
                setLoading(true);
                setError("");

                const response = await fetch(
                    `http://localhost:8000/events/${eventId}`,
                    {
                        credentials: "include",
                        signal: controller.signal,
                    }
                );

                if (!response.ok) {
                    const data = await response.json().catch(() => null);

                    throw new Error(
                        typeof data?.detail === "string"
                            ? data.detail
                            : `Failed to retrieve event: ${response.status}`
                    );
                }

                const data: EventDetails = await response.json();

                if (!controller.signal.aborted) {
                    setEvent(data);
                }

            } catch (err) {
                if (!controller.signal.aborted) {
                    setEvent(null);

                    setError(
                        err instanceof Error
                            ? err.message
                            : "Failed to load event."
                    );
                }

            } finally {
                if (!controller.signal.aborted) {
                    setLoading(false);
                }
            }
        }

        void loadEvent();

        return () => controller.abort();

    }, [authLoading, user, eventId, refreshKey]);

// Retrieve inventory assigned to the event
useEffect(() => {
    if (
        authLoading ||
        !user ||
        user.must_change_password ||
        !eventId
    ) {
        return;
    }

    const controller = new AbortController();

    async function loadEventItems() {
        try {
            setItemsLoading(true);
            setItemsError("");
            setEventItems([]);
            setTotalQuantity(0);

            const response = await fetch(
                `http://localhost:8000/events/${eventId}/items`,
                {
                    credentials: "include",
                    signal: controller.signal,
                }
            );

            if (!response.ok) {
                const data = await response.json().catch(() => null);

                throw new Error(
                    typeof data?.detail === "string"
                        ? data.detail
                        : `Failed to retrieve inventory: ${response.status}`
                );
            }

            const data: EventItemsResponse =
                await response.json();

            if (controller.signal.aborted) return;

            setEventItems(data.items);
            setTotalQuantity(data.total_quantity);

        } catch (err) {
            if (!controller.signal.aborted) {
                setItemsError(
                    err instanceof Error
                        ? err.message
                        : "Failed to retrieve assigned inventory."
                );
            }

        } finally {
            if (!controller.signal.aborted) {
                setItemsLoading(false);
            }
        }
    }

    void loadEventItems();

    return () => controller.abort();

}, [authLoading, user, eventId, itemsRefreshKey]);

// Retrieve event activity history
useEffect(() => {
    if (
        authLoading ||
        !user ||
        user.must_change_password ||
        !eventId
    ) {
        return;
    }

    const controller = new AbortController();

    async function loadEventActivity() {
        try {
            setActivityLoading(true);
            setActivityError("");

            const response = await fetch(
                `http://localhost:8000/events/${eventId}/activity?limit=${ACTIVITY_PAGE_SIZE}&offset=${activityOffset}`,
                {
                    credentials: "include",
                    signal: controller.signal,
                }
            );

            if (!response.ok) {
                const data = await response.json().catch(() => null);

                throw new Error(
                    typeof data?.detail === "string"
                        ? data.detail
                        : `Failed to retrieve activity: ${response.status}`
                );
            }

            const data: EventActivityResponse =
                await response.json();

            if (controller.signal.aborted) return;

            setActivity(data.activity);
            setActivityTotal(data.total);

        } catch (err) {
            if (!controller.signal.aborted) {
                setActivityError(
                    err instanceof Error
                        ? err.message
                        : "Failed to retrieve event activity."
                );
            }

        } finally {
            if (!controller.signal.aborted) {
                setActivityLoading(false);
            }
        }
    }

    void loadEventActivity();

    return () => controller.abort();

}, [
    authLoading,
    user,
    eventId,
    activityOffset,
    activityRefreshKey
]);

// Retrieve warehouse pull sheet revision history
useEffect(() => {
    if (
        authLoading ||
        !user ||
        user.must_change_password ||
        !eventId
    ) {
        return;
    }

    const controller = new AbortController();

    async function loadPullSheetHistory() {
        try {
            setPullSheetHistoryLoading(true);
            setPullSheetHistoryError("");
            setPullSheetHistory([]);

            const response = await fetch(
                `http://localhost:8000/events/${eventId}/pull-sheets`,
                {
                    credentials: "include",
                    signal: controller.signal,
                }
            );

            if (!response.ok) {
                const data = await response.json().catch(() => null);

                throw new Error(
                    typeof data?.detail === "string"
                        ? data.detail
                        : `Failed to retrieve pull sheets: ${response.status}`
                );
            }

            const data: PullSheetHistoryResponse =
                await response.json();

            if (controller.signal.aborted) return;

            setPullSheetHistory(data.pull_sheets);

        } catch (err) {
            if (!controller.signal.aborted) {
                setPullSheetHistoryError(
                    err instanceof Error
                        ? err.message
                        : "Failed to retrieve pull sheet history."
                );
            }

        } finally {
            if (!controller.signal.aborted) {
                setPullSheetHistoryLoading(false);
            }
        }
    }

    void loadPullSheetHistory();

    return () => controller.abort();

}, [
    authLoading,
    user,
    eventId,
    pullSheetHistoryRefreshKey
]);

// Modify assigned inventory
async function modifyEventItem(
    itemId: string,
    method: "PATCH" | "DELETE",
    data?: EventItemUpdate
) {
    if (
        !user ||
        user.must_change_password ||
        !eventId ||
        !canModifyItems ||
        loading ||
        itemsLoading ||
        error ||
        itemsError ||
        mutationInProgressRef.current ||
        finalizingPullSheetRef.current
    ) {
        return false;
    }

    mutationInProgressRef.current = true;
    setUpdatingItemId(itemId);
    setMutationError("");

    try {
        const response = await fetch(
            `http://localhost:8000/events/${eventId}/items/${itemId}`,
            {
                method,
                credentials: "include",
                ...(data !== undefined
                    ? {
                        headers: {
                            "Content-Type": "application/json",
                        },
                        body: JSON.stringify(data),
                    }
                    : {}),
            }
        );

        if (!response.ok) {
            const result = await response.json().catch(() => null);

            throw new Error(
                typeof result?.detail === "string"
                    ? result.detail
                    : `Inventory operation failed: ${response.status}`
            );
        }

        // Refresh event information, assigned inventory, and activity history
        setLoading(true);
        setItemsLoading(true);
        setActivityLoading(true);

        setRefreshKey((key) => key + 1);
        setItemsRefreshKey((key) => key + 1);

        setActivityOffset(0);
        setActivityRefreshKey((key) => key + 1);

        return true;

    } catch (err) {
        setMutationError(
            err instanceof Error
                ? err.message
                : "Failed to modify assigned inventory."
        );

        return false;

    } finally {
        mutationInProgressRef.current = false;
        setUpdatingItemId(null);
    }
}

// Update an assigned item
async function updateEventItem(
    itemId: string,
    data: EventItemUpdate
) {
    return modifyEventItem(itemId, "PATCH", data);
}

// Remove an assigned item
async function removeEventItem(itemId: string) {
    return modifyEventItem(itemId, "DELETE");
}

// Confirm and remove an assigned item
async function handleRemoveItem(item: EventItem) {
    if (
        !canModifyItems ||
        updatingItemId !== null ||
        editingNotesItemId !== null ||
        mutationInProgressRef.current ||
        finalizingPullSheetRef.current
    ) {
        return;
    }

    const confirmed = window.confirm(
        `Remove ${item.name} from this event?\n\n` +
        `Assigned quantity: ${item.quantity}\n\n` +
        "This will not remove the item from warehouse inventory."
    );

    if (!confirmed) return;

    await removeEventItem(item.id);
}


// Begin editing item notes
function startEditingNotes(item: EventItem) {
    if (
        !canModifyItems ||
        updatingItemId !== null ||
        editingNotesItemId !== null ||
        finalizingPullSheetRef.current
    ) {
        return;
    }

    setMutationError("");
    setEditingNotesItemId(item.id);
    setNotesDraft(item.notes ?? "");
}

// Cancel editing item notes
function cancelEditingNotes() {
    setEditingNotesItemId(null);
    setNotesDraft("");
}

// Save item notes
async function saveItemNotes(item: EventItem) {
    if (editingNotesItemId !== item.id) return;

    const normalizedNotes = notesDraft.trim() || null;

    if (normalizedNotes === (item.notes ?? null)) {
        cancelEditingNotes();
        return;
    }

    const success = await updateEventItem(item.id, {
        notes: normalizedNotes,
    });

    if (success) {
        cancelEditingNotes();
    }
}

// Finalize a warehouse pull sheet
async function finalizePullSheet() {
    if (
        !user ||
        user.must_change_password ||
        !eventId ||
        !event ||
        !canModifyItems ||
        loading ||
        itemsLoading ||
        error ||
        itemsError ||
        eventItems.length === 0 ||
        updatingItemId !== null ||
        editingNotesItemId !== null ||
        mutationInProgressRef.current ||
        finalizingPullSheetRef.current
    ) {
        return;
    }

    const confirmed = window.confirm(
        `Finalize a warehouse pull sheet for ${event.name}?\n\n` +
        `Unique items: ${eventItems.length}\n` +
        `Total quantity: ${totalQuantity}\n\n` +
        "This will create a permanent revision of the current event and assigned inventory. " +
        "Warehouse stock will not be deducted."
    );

    if (!confirmed) return;

    finalizingPullSheetRef.current = true;
    setFinalizingPullSheet(true);
    setPullSheetError("");

    try {
        const response = await fetch(
            `http://localhost:8000/events/${eventId}/pull-sheets`,
            {
                method: "POST",
                credentials: "include",
            }
        );

        if (!response.ok) {
            const data = await response.json().catch(() => null);

            throw new Error(
                typeof data?.detail === "string"
                    ? data.detail
                    : `Failed to finalize pull sheet: ${response.status}`
            );
        }

        // Refresh warehouse pull sheet revision history
        setPullSheetHistoryLoading(true);
        setPullSheetHistoryRefreshKey((key) => key + 1);

        // Refresh event information
        setLoading(true);
        setRefreshKey((key) => key + 1);

        // Refresh activity history
        setActivityLoading(true);
        setActivityOffset(0);
        setActivityRefreshKey((key) => key + 1);

    } catch (err) {
        setPullSheetError(
            err instanceof Error
                ? err.message
                : "Failed to finalize warehouse pull sheet."
        );

    } finally {
        finalizingPullSheetRef.current = false;
        setFinalizingPullSheet(false);
    }
}

// Download a finalized warehouse pull sheet
async function downloadPullSheet(
    pullSheetId: string,
    revisionNumber: number,
    eventName: string
) {
    if (
        !user ||
        user.must_change_password ||
        !eventId ||
        !pullSheetId ||
        downloadingPullSheet
    ) {
        return;
    }

    setDownloadingPullSheet(true);
    setPullSheetError("");

    let downloadUrl: string | null = null;

    try {
        const response = await fetch(
            `http://localhost:8000/events/${eventId}/pull-sheets/${pullSheetId}/pdf`,
            {
                credentials: "include",
            }
        );

        if (!response.ok) {
            const data = await response.json().catch(() => null);

            throw new Error(
                typeof data?.detail === "string"
                    ? data.detail
                    : `Failed to download pull sheet: ${response.status}`
            );
        }

        const blob = await response.blob();

        downloadUrl = URL.createObjectURL(blob);

        const safeEventName =
            eventName
                .replace(/[^a-zA-Z0-9_-]+/g, "-")
                .replace(/^-+|-+$/g, "")
                .slice(0, 100) || "Event";

        const revision =
            String(revisionNumber).padStart(2, "0");

        const link = document.createElement("a");

        link.href = downloadUrl;
        link.download =
            `${safeEventName}-Pull-Sheet-Rev-${revision}.pdf`;

        document.body.appendChild(link);
        link.click();
        link.remove();

    } catch (err) {
        setPullSheetError(
            err instanceof Error
                ? err.message
                : "Failed to download warehouse pull sheet."
        );

    } finally {
        if (downloadUrl) {
            const url = downloadUrl;

            window.setTimeout(() => {
                URL.revokeObjectURL(url);
            }, 1000);
        }

        setDownloadingPullSheet(false);
    }
}

    if (authLoading || !user || user.must_change_password) {
        return <p className="p-8">Checking access...</p>;
    }

    return (
        <div className="mx-auto w-full max-w-7xl px-6 py-10">

            {/* Back navigation */}
            <Link
                href="/events"
                className="text-sm text-gray-400 hover:text-white"
            >
                ← Back to Events
            </Link>

            {/* Loading state */}
            {loading && (
                <p className="mt-8 text-gray-400">
                    Loading event...
                </p>
            )}

            {/* Error state */}
            {!loading && error && (
                <div
                    role="alert"
                    className="mt-6 rounded-lg border border-red-900 bg-red-950/30 p-4"
                >
                    <p className="text-sm text-red-400">
                        {error}
                    </p>

                    <button
                        type="button"
                        onClick={() =>
                            setRefreshKey((key) => key + 1)
                        }
                        className="mt-2 text-sm text-gray-300 underline"
                    >
                        Try Again
                    </button>
                </div>
            )}

            {/* Event details */}
            {!loading && !error && event && (
                <>

                    {/* Event heading */}
                    <div className="mt-6 flex flex-wrap items-start justify-between gap-4">

                        <div className="min-w-0">

                            <div className="flex flex-wrap items-center gap-3">

                                <h1 className="break-words text-3xl font-semibold">
                                    {event.name}
                                </h1>

                                <span
                                    className={`rounded-full px-3 py-1 text-xs font-medium capitalize ${
                                        STATUS_STYLES[event.status]
                                    }`}
                                >
                                    {event.status}
                                </span>

                            </div>

                            <p className="mt-2 text-sm text-gray-400">
                                Created by {event.created_by_name}
                            </p>
                        </div>

                        <Link
                            href={`/events/${eventId}/edit`}
                            className="rounded-lg border border-gray-700 px-5 py-3 text-sm font-medium text-gray-300 hover:bg-zinc-800"
                        >
                            Edit Event
                        </Link>

                    </div>                    

                    {/* Event overview */}
                    <div className="mt-8 grid grid-cols-1 gap-6 xl:grid-cols-3">

                        {/* Event information */}
                        <div className="rounded-xl border border-gray-800 bg-zinc-950 p-6 xl:col-span-2">

                            <h2 className="text-xl font-semibold">
                                Event Information
                            </h2>

                            <div className="mt-6">

                                <p className="text-sm text-gray-500">
                                    Description
                                </p>

                                <p className="mt-2 whitespace-pre-wrap break-words text-sm text-gray-300">
                                    {event.description || "No description provided."}
                                </p>

                            </div>

                            {/* Event scheduling */}
                            <div className="mt-6 grid grid-cols-1 gap-5 border-t border-gray-800 pt-6 sm:grid-cols-3">

                                <div>
                                    <p className="text-sm text-gray-500">
                                        Delivery Date
                                    </p>

                                    <p className="mt-2 text-sm">
                                        {formatDate(event.delivery_date)}
                                    </p>
                                </div>

                                <div>
                                    <p className="text-sm text-gray-500">
                                        Event Date
                                    </p>

                                    <p className="mt-2 text-sm">
                                        {formatDate(event.event_date)}
                                    </p>
                                </div>

                                <div>
                                    <p className="text-sm text-gray-500">
                                        Pickup Date
                                    </p>

                                    <p className="mt-2 text-sm">
                                        {formatDate(event.pickup_date)}
                                    </p>
                                </div>

                            </div>

                            {/* Location */}
                            <div className="mt-6 border-t border-gray-800 pt-6">

                                <p className="text-sm text-gray-500">
                                    Location
                                </p>

                                <p className="mt-2 whitespace-pre-wrap break-words text-sm">
                                    {event.location || "Not specified"}
                                </p>

                            </div>

                        </div>

                        {/* Event summary */}
                        <div className="rounded-xl border border-gray-800 bg-zinc-950 p-6">

                            <h2 className="text-xl font-semibold">
                                Event Summary
                            </h2>

                            <div className="mt-6">

                                <p className="text-sm text-gray-500">
                                    Assigned Inventory Items
                                </p>

                                <p className="mt-2 text-3xl font-semibold">
                                    {event.item_count}
                                </p>

                            </div>

                            <div className="mt-6 space-y-5 border-t border-gray-800 pt-6">

                                <div>
                                    <p className="text-sm text-gray-500">
                                        Created By
                                    </p>

                                    <p className="mt-1 text-sm">
                                        {event.created_by_name}
                                    </p>
                                </div>

                                <div>
                                    <p className="text-sm text-gray-500">
                                        Created At
                                    </p>

                                    <p className="mt-1 text-sm">
                                        {formatTimestamp(event.created_at)}
                                    </p>
                                </div>

                                <div>
                                    <p className="text-sm text-gray-500">
                                        Last Updated
                                    </p>

                                    <p className="mt-1 text-sm">
                                        {formatTimestamp(event.updated_at)}
                                    </p>
                                </div>

                            </div>

                        </div>

                    </div>

                    {/* Warehouse instructions */}
                    <div className="mt-6 rounded-xl border border-gray-800 bg-zinc-950 p-6">

                        <h2 className="text-xl font-semibold">
                            Warehouse Instructions
                        </h2>

                        <p className="mt-4 whitespace-pre-wrap break-words text-sm text-gray-300">
                            {event.instructions || "No warehouse instructions provided."}
                        </p>

                    </div>
                    {/* Assigned inventory */}
                    <section className="mt-6 rounded-xl border border-gray-800 bg-zinc-950 p-6">

                        {/* Section heading */}
                        <div className="flex flex-wrap items-center justify-between gap-4">

                            <h2 className="text-xl font-semibold">
                                Assigned Inventory
                            </h2>

                            {!itemsLoading && !itemsError && (
                                <p className="text-sm text-gray-400">
                                    {eventItems.length} unique items
                                    {" · "}
                                    {totalQuantity} total quantity
                                </p>
                            )}

                        </div>

                        {/* Mutation error */}
                        {mutationError && (
                            <div
                                role="alert"
                                className="mt-4 rounded-lg border border-red-900 bg-red-950/30 p-4"
                            >
                                <p className="text-sm text-red-400">
                                    {mutationError}
                                </p>

                                <button
                                    type="button"
                                    onClick={() => setMutationError("")}
                                    className="mt-2 text-xs text-gray-400 underline hover:text-white"
                                >
                                    Dismiss
                                </button>
                            </div>
                        )}
    
                        {/* Loading state */}
                        {itemsLoading && (
                            <p className="mt-6 text-sm text-gray-400">
                                Loading assigned inventory...
                            </p>
                        )}

                        {/* Error state */}
                        {!itemsLoading && itemsError && (
                            <div
                                role="alert"
                                className="mt-6 rounded-lg border border-red-900 bg-red-950/30 p-4"
                            >
                                <p className="text-sm text-red-400">
                                    {itemsError}
                                </p>

                                <button
                                    type="button"
                                    onClick={() =>
                                        setItemsRefreshKey((key) => key + 1)
                                    }
                                    className="mt-2 text-sm text-gray-300 underline"
                                >
                                    Try Again
                                </button>
                            </div>
                        )}

                        {/* Empty state */}
                        {!itemsLoading &&
                            !itemsError &&
                            eventItems.length === 0 && (
                                <div className="mt-6 rounded-lg border border-dashed border-gray-800 p-8 text-center">

                                    <p className="text-sm text-gray-400">
                                        No inventory has been assigned to this event.
                                    </p>

                                    <Link
                                        href="/inventory"
                                        className="mt-4 inline-block rounded-lg border border-gray-700 px-4 py-2 text-sm hover:bg-zinc-800"
                                    >
                                        Browse Inventory
                                    </Link>

                                </div>
                            )}

                        {/* Assigned item list */}
                        {!itemsLoading &&
                            !itemsError &&
                            eventItems.length > 0 && (
                                <div className="mt-6 space-y-4">

                                    {eventItems.map((item) => (
                                        <div
                                            key={item.id}
                                            className="rounded-xl border border-gray-800 p-5"
                                        >

                                            {/* Item overview */}
                                            <div className="flex flex-wrap items-start gap-5">

                                                {/* Item photo */}
                                                <Link
                                                    href={`/inventory/${item.inventory_item_id}`}
                                                    className="w-32 shrink-0 overflow-hidden rounded-lg border border-gray-800"
                                                >
                                                    <InventoryPhoto
                                                        photoId={item.preview_photo_id}
                                                        itemName={item.name}
                                                    />
                                                </Link>

                                                {/* Item information */}
                                                <div className="min-w-0 flex-1">

                                                    <Link
                                                        href={`/inventory/${item.inventory_item_id}`}
                                                        className="break-words text-lg font-semibold hover:underline"
                                                    >
                                                        {item.name}
                                                    </Link>

                                                    <p className="mt-2 text-sm text-gray-400">
                                                        Color: {item.colors || "Unknown"}
                                                    </p>

                                                    <p className="mt-1 text-sm text-gray-400">
                                                        Size: {item.size || "Not specified"}
                                                    </p>

                                                </div>

                                                {/* Assigned quantity */}
                                                <div className="min-w-20 text-center">

                                                    <p className="text-sm text-gray-500">
                                                        Quantity
                                                    </p>

                                                    {canModifyItems ? (
                                                        <div className="mt-2 flex items-center justify-center gap-3">

                                                            <button
                                                                type="button"
                                                                aria-label={`Decrease quantity of ${item.name}`}                                                    
                                                                disabled={
                                                                    item.quantity <= 1 ||
                                                                    updatingItemId !== null ||
                                                                    editingNotesItemId !== null ||
                                                                    finalizingPullSheet
                                                                }
                                                                onClick={() =>
                                                                    void updateEventItem(item.id, {
                                                                        quantity: item.quantity - 1,
                                                                    })
                                                                }
                                                                className="flex h-9 w-9 items-center justify-center rounded-lg border border-gray-700 text-lg hover:bg-zinc-800 disabled:cursor-not-allowed disabled:opacity-40"
                                                            >
                                                                −
                                                            </button>

                                                            <span className="min-w-8 text-xl font-semibold">
                                                                {item.quantity}
                                                            </span>

                                                            <button
                                                                type="button"
                                                                aria-label={`Increase quantity of ${item.name}`}
                                                                disabled={
                                                                    updatingItemId !== null ||
                                                                    editingNotesItemId !== null ||
                                                                    finalizingPullSheet
                                                                }
                                                                onClick={() =>
                                                                    void updateEventItem(item.id, {
                                                                        quantity: item.quantity + 1,
                                                                    })
                                                                }
                                                                className="flex h-9 w-9 items-center justify-center rounded-lg border border-gray-700 text-lg hover:bg-zinc-800 disabled:cursor-not-allowed disabled:opacity-40"
                                                            >
                                                                +
                                                            </button>

                                                        </div>
                                                    ) : (
                                                        <p className="mt-2 text-2xl font-semibold">
                                                            {item.quantity}
                                                        </p>
                                                    )}

                                                    {updatingItemId === item.id && (
                                                        <p className="mt-2 text-xs text-gray-500">
                                                            Updating...
                                                        </p>
                                                    )}

                                                </div>

                                            </div>

                                            {/* Item notes */}
                                            {/* <div className="mt-5 border-t border-gray-800 pt-5">

                                                <p className="text-sm text-gray-500">
                                                    Item Notes
                                                </p>

                                                <p className="mt-2 whitespace-pre-wrap break-words text-sm text-gray-300">
                                                    {item.notes || "No notes provided."}
                                                </p>

                                            </div> */}





                                            {/* Item notes */}
                                            <div className="mt-5 border-t border-gray-800 pt-5">

                                                <div className="flex items-center justify-between gap-3">

                                                    <p className="text-sm text-gray-500">
                                                        Item Notes
                                                    </p>

                                                    {canModifyItems && editingNotesItemId !== item.id && (
                                                        <button
                                                            type="button"
                                                            disabled={
                                                                updatingItemId !== null ||
                                                                editingNotesItemId !== null ||
                                                                finalizingPullSheet
                                                            }
                                                            onClick={() => startEditingNotes(item)}
                                                            className="text-xs text-gray-400 hover:text-white disabled:cursor-not-allowed disabled:opacity-40"
                                                        >
                                                            Edit Notes
                                                        </button>
                                                    )}

                                                </div>

                                                {editingNotesItemId === item.id && canModifyItems ? (
                                                    <div className="mt-3">

                                                        <textarea
                                                            value={notesDraft}
                                                            onChange={(e) => setNotesDraft(e.target.value)}
                                                            disabled={updatingItemId !== null}
                                                            aria-label={`Notes for ${item.name}`}
                                                            placeholder="Add instructions or notes for this item..."
                                                            rows={3}
                                                            className="w-full resize-y rounded-lg border border-gray-700 bg-zinc-900 px-4 py-3 text-sm text-gray-300 focus:border-gray-500 focus:outline-none disabled:opacity-50"
                                                        />

                                                        <div className="mt-3 flex justify-end gap-3">

                                                            <button
                                                                type="button"
                                                                disabled={updatingItemId !== null}
                                                                onClick={cancelEditingNotes}
                                                                className="rounded-lg border border-gray-700 px-4 py-2 text-sm text-gray-400 hover:bg-zinc-800 disabled:opacity-50"
                                                            >
                                                                Cancel
                                                            </button>

                                                            <button
                                                                type="button"
                                                                disabled={
                                                                    updatingItemId !== null ||
                                                                    (notesDraft.trim() || null) ===
                                                                        (item.notes ?? null)
                                                                }
                                                                onClick={() => void saveItemNotes(item)}
                                                                className="rounded-lg bg-white px-4 py-2 text-sm font-medium text-black hover:bg-gray-200 disabled:cursor-not-allowed disabled:opacity-50"
                                                            >
                                                                {updatingItemId === item.id
                                                                    ? "Saving..."
                                                                    : "Save Notes"}
                                                            </button>

                                                        </div>

                                                    </div>
                                                ) : (
                                                    <p className="mt-2 whitespace-pre-wrap break-words text-sm text-gray-300">
                                                        {item.notes || "No notes provided."}
                                                    </p>
                                                )}

                                            </div>

                                            {/* Remove assigned item */}
                                            {canModifyItems && (
                                                <div className="mt-5 flex justify-end border-t border-gray-800 pt-4">

                                                    <button
                                                        type="button"
                                                        disabled={
                                                            updatingItemId !== null ||
                                                            editingNotesItemId !== null ||
                                                            finalizingPullSheet
                                                        }
                                                        onClick={() => void handleRemoveItem(item)}
                                                        className="rounded-lg border border-red-900 px-4 py-2 text-sm font-medium text-red-400 hover:bg-red-950/40 disabled:cursor-not-allowed disabled:opacity-40"
                                                    >
                                                        Remove Item
                                                    </button>

                                                </div>
                                            )}                                            

                                        </div>
                                    ))}

                                </div>
                            )}

                    </section>

                    {/* Warehouse pull sheets */}
                    <section className="mt-6 rounded-xl border border-gray-800 bg-zinc-950 p-6">

                        {/* Section heading */}
                        <div className="flex flex-wrap items-start justify-between gap-4">

                            <div>
                                <h2 className="text-xl font-semibold">
                                    Warehouse Pull Sheets
                                </h2>

                                <p className="mt-1 text-sm text-gray-500">
                                    Generate a finalized snapshot of this event and its assigned inventory.
                                </p>
                            </div>

                            <button
                                type="button"
                                disabled={
                                    !canModifyItems ||
                                    loading ||
                                    itemsLoading ||
                                    !!error ||
                                    !!itemsError ||
                                    eventItems.length === 0 ||
                                    updatingItemId !== null ||
                                    editingNotesItemId !== null ||
                                    finalizingPullSheet ||
                                    downloadingPullSheet
                                }
                                onClick={() => void finalizePullSheet()}
                                className="rounded-lg bg-white px-5 py-3 text-sm font-medium text-black hover:bg-gray-200 disabled:cursor-not-allowed disabled:opacity-40"
                            >
                                {finalizingPullSheet
                                    ? "Finalizing..."
                                    : "Finalize Pull Sheet"}
                            </button>

                        </div>

                        {/* Pull sheet error */}
                        {pullSheetError && (
                            <div
                                role="alert"
                                className="mt-4 rounded-lg border border-red-900 bg-red-950/30 p-4"
                            >
                                <p className="text-sm text-red-400">
                                    {pullSheetError}
                                </p>

                                <button
                                    type="button"
                                    onClick={() => setPullSheetError("")}
                                    className="mt-2 text-xs text-gray-400 underline hover:text-white"
                                >
                                    Dismiss
                                </button>
                            </div>
                        )}

                        {/* Finalization restrictions */}
                        {!canModifyItems ? (
                            <p className="mt-4 text-sm text-gray-500">
                                New pull sheets cannot be finalized for completed or cancelled events.
                            </p>
                        ) : !itemsLoading &&
                            !itemsError &&
                            eventItems.length === 0 ? (
                            <p className="mt-4 text-sm text-gray-500">
                                Assign inventory to this event before finalizing a pull sheet.
                            </p>
                        ) : editingNotesItemId !== null ? (
                            <p className="mt-4 text-sm text-gray-500">
                                Save or cancel your item notes before finalizing.
                            </p>
                        ) : null}

                        {/* Warehouse pull sheet revision history */}
                        <div className="mt-6 border-t border-gray-800 pt-6">

                            {/* Revision history heading */}
                            <div className="flex flex-wrap items-center justify-between gap-3">

                                <h3 className="text-lg font-semibold">
                                    Revision History
                                </h3>

                                {!pullSheetHistoryLoading && !pullSheetHistoryError && (
                                    <p className="text-sm text-gray-400">
                                        {pullSheetHistory.length}{" "}
                                        {pullSheetHistory.length === 1
                                            ? "revision"
                                            : "revisions"}
                                    </p>
                                )}

                            </div>

                            {/* Loading state */}
                            {pullSheetHistoryLoading && (
                                <p className="mt-5 text-sm text-gray-400">
                                    Loading pull sheet history...
                                </p>
                            )}

                            {/* Error state */}
                            {!pullSheetHistoryLoading && pullSheetHistoryError && (
                                <div
                                    role="alert"
                                    className="mt-5 rounded-lg border border-red-900 bg-red-950/30 p-4"
                                >
                                    <p className="text-sm text-red-400">
                                        {pullSheetHistoryError}
                                    </p>

                                    <button
                                        type="button"
                                        onClick={() =>
                                            setPullSheetHistoryRefreshKey((key) => key + 1)
                                        }
                                        className="mt-2 text-sm text-gray-300 underline"
                                    >
                                        Try Again
                                    </button>
                                </div>
                            )}

                            {/* Empty state */}
                            {!pullSheetHistoryLoading &&
                                !pullSheetHistoryError &&
                                pullSheetHistory.length === 0 && (
                                    <div className="mt-5 rounded-lg border border-dashed border-gray-800 p-8 text-center">

                                        <p className="text-sm text-gray-400">
                                            No warehouse pull sheets have been finalized.
                                        </p>

                                    </div>
                                )}

                            {/* Finalized revisions */}
                            {!pullSheetHistoryLoading &&
                                !pullSheetHistoryError &&
                                pullSheetHistory.length > 0 && (
                                    <div className="mt-5 space-y-4">

                                        {pullSheetHistory.map((revision, index) => (
                                            <div
                                                key={revision.id}
                                                className="rounded-xl border border-gray-800 p-5"
                                            >

                                                {/* Revision heading */}
                                                <div className="flex flex-wrap items-center justify-between gap-3">

                                                    <h4 className="text-lg font-semibold">
                                                        Revision{" "}
                                                        {String(
                                                            revision.revision_number
                                                        ).padStart(2, "0")}
                                                    </h4>

                                                    {index === 0 && (
                                                        <span className="rounded-full bg-green-950 px-3 py-1 text-xs font-medium text-green-400">
                                                            Latest Revision
                                                        </span>
                                                    )}

                                                </div>

                                                {/* Revision summary */}
                                                <div className="mt-5 grid grid-cols-2 gap-5 sm:grid-cols-4">

                                                    <div>
                                                        <p className="text-xs text-gray-500">
                                                            Unique Items
                                                        </p>

                                                        <p className="mt-2 text-xl font-semibold">
                                                            {revision.total_items}
                                                        </p>
                                                    </div>

                                                    <div>
                                                        <p className="text-xs text-gray-500">
                                                            Total Quantity
                                                        </p>

                                                        <p className="mt-2 text-xl font-semibold">
                                                            {revision.total_quantity}
                                                        </p>
                                                    </div>

                                                    <div>
                                                        <p className="text-xs text-gray-500">
                                                            Finalized By
                                                        </p>

                                                        <p className="mt-2 text-sm">
                                                            {revision.finalized_by_name}
                                                        </p>
                                                    </div>

                                                    <div>
                                                        <p className="text-xs text-gray-500">
                                                            Finalized At
                                                        </p>

                                                        <p className="mt-2 text-sm">
                                                            {formatTimestamp(
                                                                revision.finalized_at
                                                            )}
                                                        </p>
                                                    </div>

                                                </div>

                                                {/* Download revision */}
                                                <div className="mt-5 flex justify-end border-t border-gray-800 pt-5">

                                                    <button
                                                        type="button"
                                                        disabled={
                                                            downloadingPullSheet ||
                                                            finalizingPullSheet
                                                        }
                                                        onClick={() =>
                                                            void downloadPullSheet(
                                                                revision.id,
                                                                revision.revision_number,
                                                                revision.event_name
                                                            )
                                                        }
                                                        className="rounded-lg border border-gray-700 px-5 py-3 text-sm font-medium text-gray-300 hover:bg-zinc-800 disabled:cursor-not-allowed disabled:opacity-40"
                                                    >
                                                        Download PDF
                                                    </button>

                                                </div>

                                            </div>
                                        ))}

                                    </div>
                                )}

                        </div>                        
                        <p className="mt-5 text-xs text-gray-500">
                            Finalization creates a permanent revision of the current
                            event and assigned inventory. Warehouse stock is not deducted.
                        </p>

                    </section>


                    {/* Event activity history */}
                    <section className="mt-6 rounded-xl border border-gray-800 bg-zinc-950 p-6">

                        {/* Section heading */}
                        <div className="flex flex-wrap items-center justify-between gap-4">

                            <div>
                                <h2 className="text-xl font-semibold">
                                    Activity History
                                </h2>

                                <p className="mt-1 text-sm text-gray-500">
                                    Track changes and actions performed on this event.
                                </p>
                            </div>

                            {!activityLoading && !activityError && (
                                <p className="text-sm text-gray-400">
                                    {activityTotal} activity records
                                </p>
                            )}

                        </div>

                        {/* Loading state */}
                        {activityLoading && (
                            <p className="mt-6 text-sm text-gray-400">
                                Loading activity history...
                            </p>
                        )}

                        {/* Error state */}
                        {!activityLoading && activityError && (
                            <div
                                role="alert"
                                className="mt-6 rounded-lg border border-red-900 bg-red-950/30 p-4"
                            >
                                <p className="text-sm text-red-400">
                                    {activityError}
                                </p>

                                <button
                                    type="button"
                                    onClick={() =>
                                        setActivityRefreshKey((key) => key + 1)
                                    }
                                    className="mt-2 text-sm text-gray-300 underline"
                                >
                                    Try Again
                                </button>
                            </div>
                        )}

                        {/* Empty state */}
                        {!activityLoading &&
                            !activityError &&
                            activity.length === 0 && (
                                <div className="mt-6 rounded-lg border border-dashed border-gray-800 p-8 text-center">
                                    <p className="text-sm text-gray-400">
                                        No activity records found.
                                    </p>
                                </div>
                            )}

                        {/* Activity records */}
                        {!activityLoading &&
                            !activityError &&
                            activity.length > 0 && (
                                <div className="mt-6 space-y-4">

                                    {activity.map((entry) => (
                                        <div
                                            key={entry.id}
                                            className="rounded-xl border border-gray-800 p-5"
                                        >

                                            {/* Activity heading */}
                                            <div className="flex flex-wrap items-start justify-between gap-3">

                                                <h3 className="text-sm font-semibold">
                                                    {getActivityTitle(entry.action)}
                                                </h3>

                                                <p className="text-xs text-gray-500">
                                                    {formatTimestamp(entry.created_at)}
                                                </p>

                                            </div>

                                            {/* Activity description */}
                                            <p className="mt-3 whitespace-pre-wrap break-words text-sm text-gray-300">
                                                {getActivityDescription(entry)}
                                            </p>

                                            {/* Expandable activity details */}
                                            {(entry.previous_values ||
                                                entry.new_values) && (
                                                <details className="mt-4 border-t border-gray-800 pt-4">

                                                    <summary className="cursor-pointer text-xs text-gray-400 hover:text-white">
                                                        View activity details
                                                    </summary>

                                                    <div className="mt-4 grid grid-cols-1 gap-4 md:grid-cols-2">

                                                        {/* Previous values */}
                                                        <div className="min-w-0 rounded-lg border border-gray-800 bg-zinc-900 p-4">

                                                            <h4 className="text-xs font-semibold text-gray-400">
                                                                Previous Values
                                                            </h4>

                                                            {entry.previous_values &&
                                                            Object.keys(entry.previous_values).length > 0 ? (
                                                                <div className="mt-3 space-y-3">

                                                                    {Object.entries(
                                                                        entry.previous_values
                                                                    ).map(([field, value]) => (
                                                                        <div key={field}>

                                                                            <p className="text-xs text-gray-500">
                                                                                {formatActivityField(field)}
                                                                            </p>

                                                                            <p className="mt-1 whitespace-pre-wrap break-words text-sm text-gray-300">
                                                                                {formatActivityValue(value)}
                                                                            </p>

                                                                        </div>
                                                                    ))}

                                                                </div>
                                                            ) : (
                                                                <p className="mt-3 text-xs text-gray-500">
                                                                    No previous values recorded.
                                                                </p>
                                                            )}

                                                        </div>

                                                        {/* New values */}
                                                        <div className="min-w-0 rounded-lg border border-gray-800 bg-zinc-900 p-4">

                                                            <h4 className="text-xs font-semibold text-gray-400">
                                                                New Values
                                                            </h4>

                                                            {entry.new_values &&
                                                            Object.keys(entry.new_values).length > 0 ? (
                                                                <div className="mt-3 space-y-3">

                                                                    {Object.entries(
                                                                        entry.new_values
                                                                    ).map(([field, value]) => (
                                                                        <div key={field}>

                                                                            <p className="text-xs text-gray-500">
                                                                                {formatActivityField(field)}
                                                                            </p>

                                                                            <p className="mt-1 whitespace-pre-wrap break-words text-sm text-gray-300">
                                                                                {formatActivityValue(value)}
                                                                            </p>

                                                                        </div>
                                                                    ))}

                                                                </div>
                                                            ) : (
                                                                <p className="mt-3 text-xs text-gray-500">
                                                                    No new values recorded.
                                                                </p>
                                                            )}

                                                        </div>

                                                    </div>

                                                </details>
                                            )}

                                        </div>
                                    ))}

                                </div>
                            )}

                        {/* Activity pagination */}
                        {!activityLoading &&
                            !activityError &&
                            (activityTotal > ACTIVITY_PAGE_SIZE ||
                                activityOffset > 0) && (
                                <div className="mt-6 flex flex-wrap items-center justify-between gap-4 border-t border-gray-800 pt-5">

                                    <p className="text-xs text-gray-500">
                                        {activity.length > 0
                                            ? `Showing ${activityOffset + 1}–${activityOffset + activity.length} of ${activityTotal} records`
                                            : `Showing 0 of ${activityTotal} records`}
                                    </p>

                                    <div className="flex items-center gap-3">

                                        <button
                                            type="button"
                                            disabled={activityOffset === 0}
                                            onClick={() => {
                                                setActivityLoading(true);
                                                setActivityOffset((offset) =>
                                                    Math.max(0, offset - ACTIVITY_PAGE_SIZE)
                                                );
                                            }}
                                            className="rounded-lg border border-gray-700 px-4 py-2 text-sm hover:bg-zinc-800 disabled:cursor-not-allowed disabled:opacity-40"
                                        >
                                            Previous
                                        </button>

                                        <button
                                            type="button"
                                            disabled={
                                                activityOffset + ACTIVITY_PAGE_SIZE >=
                                                activityTotal
                                            }
                                            onClick={() => {
                                                setActivityLoading(true);
                                                setActivityOffset((offset) =>
                                                    offset + ACTIVITY_PAGE_SIZE
                                                );
                                            }}
                                            className="rounded-lg border border-gray-700 px-4 py-2 text-sm hover:bg-zinc-800 disabled:cursor-not-allowed disabled:opacity-40"
                                        >
                                            Next
                                        </button>

                                    </div>

                                </div>
                            )}

                    </section>
                    
                </>
            )}

        </div>
    );
}
export default function EventDetailsPage() {
    return (
        <Suspense fallback={<p className="p-8">Loading event...</p>}>
            <EventDetailsContent />
        </Suspense>
    );
}
