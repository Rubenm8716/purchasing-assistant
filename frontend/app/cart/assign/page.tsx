"use client";

import { Suspense, useEffect, useState, useRef } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import Link from "next/link";

import { useAuth } from "../../../context/AuthContext";
import { useCart } from "../../../context/CartContext";

type EligibleStatus = "draft" | "active";

type EventRecord = {
    id: string;
    name: string;
    location: string | null;
    delivery_date: string | null;
    event_date: string | null;
    pickup_date: string | null;
    status: EligibleStatus;
    item_count: number;
};

type EventsResponse = {
    total: number;
    limit: number;
    offset: number;
    events: EventRecord[];
};

const PAGE_SIZE = 12;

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

function AssignCartContent() {
    const { user, loading: authLoading } = useAuth();
    const router = useRouter();
    const searchParams = useSearchParams();

    const createdEventId = searchParams.get("eventId");

    const {
        items,
        totalItems,
        totalQuantity,
        loading: cartLoading,
        updating,
        error: cartError,
        refreshCart,
        finalizeCart,
    } = useCart();

    // Event selection state
    const [events, setEvents] = useState<EventRecord[]>([]);
    const [selectedEvent, setSelectedEvent] =
        useState<EventRecord | null>(null);

    // Search and pagination
    const [search, setSearch] = useState("");
    const [debouncedSearch, setDebouncedSearch] = useState("");
    const [status, setStatus] = useState<EligibleStatus>("draft");
    const [offset, setOffset] = useState(0);
    const [total, setTotal] = useState(0);

    // Request state
    const [loading, setLoading] = useState(true);
    const [loadError, setLoadError] = useState("");
    const [assignmentError, setAssignmentError] = useState("");
    const [refreshKey, setRefreshKey] = useState(0);

    // Newly created event retrieval
    const [loadingCreatedEvent, setLoadingCreatedEvent] =
        useState(!!createdEventId);

    const [createdEventError, setCreatedEventError] =
        useState("");

    // Confirmation state
    const [confirmed, setConfirmed] = useState(false);
    const [submitting, setSubmitting] = useState(false);

    const submittingRef = useRef(false);

    // Verify authentication
    useEffect(() => {
        if (authLoading) return;

        if (!user) {
            router.replace("/login");
        } else if (user.must_change_password) {
            router.replace("/change-password");
        }
    }, [authLoading, user, router]);

    // Debounce event search
    useEffect(() => {
        const timeout = setTimeout(() => {
            setDebouncedSearch(search.trim());
            setOffset(0);
        }, 350);

        return () => clearTimeout(timeout);
    }, [search]);

    // Retrieve eligible events
    useEffect(() => {
        if (
            authLoading ||
            !user ||
            user.must_change_password
        ) {
            return;
        }

        const controller = new AbortController();

        async function loadEvents() {
            try {
                setLoading(true);
                setLoadError("");

                const params = new URLSearchParams({
                    limit: String(PAGE_SIZE),
                    offset: String(offset),
                    status,
                });

                if (debouncedSearch) {
                    params.set("search", debouncedSearch);
                }

                const response = await fetch(
                    `http://localhost:8000/events?${params.toString()}`,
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
                            : `Failed to retrieve events: ${response.status}`
                    );
                }

                const data: EventsResponse = await response.json();

                if (controller.signal.aborted) return;

                setEvents(data.events);
                setTotal(data.total);

            } catch (err) {
                if (!controller.signal.aborted) {
                    setEvents([]);
                    setTotal(0);

                    setLoadError(
                        err instanceof Error
                            ? err.message
                            : "Failed to retrieve events."
                    );
                }

            } finally {
                if (!controller.signal.aborted) {
                    setLoading(false);
                }
            }
        }

        void loadEvents();

        return () => controller.abort();

    }, [
        authLoading,
        user,
        debouncedSearch,
        status,
        offset,
        refreshKey,
    ]);

    // Automatically select an event created from the cart
    useEffect(() => {
        if (!createdEventId) {
            setLoadingCreatedEvent(false);
            return;
        }

        if (
            authLoading ||
            !user ||
            user.must_change_password
        ) {
            return;
        }

        const controller = new AbortController();

        async function loadCreatedEvent() {
            try {
                setLoadingCreatedEvent(true);
                setCreatedEventError("");
                setSelectedEvent(null);
                setConfirmed(false);

                const response = await fetch(
                    `http://localhost:8000/events/${encodeURIComponent(createdEventId!)}`,
                    {
                        credentials: "include",
                        signal: controller.signal,
                    }
                );

                if (!response.ok) {
                    throw new Error(
                        "Unable to retrieve the newly created event."
                    );
                }

                const event: EventRecord = await response.json();

                if (controller.signal.aborted) return;

                if (
                    event.status !== "draft" &&
                    event.status !== "active"
                ) {
                    throw new Error(
                        "This event is no longer eligible for inventory assignment."
                    );
                }

                setStatus(event.status);
                setSearch("");
                setDebouncedSearch("");
                setOffset(0);
                setSelectedEvent(event);
                setConfirmed(false);
                setAssignmentError("");

            } catch (err) {
                if (!controller.signal.aborted) {
                    setCreatedEventError(
                        err instanceof Error
                            ? err.message
                            : "Failed to retrieve the newly created event."
                    );
                }

            } finally {
                if (!controller.signal.aborted) {
                    setLoadingCreatedEvent(false);

                    // Remove the event ID after processing it
                    router.replace("/cart/assign", {
                        scroll: false,
                    });
                }
            }
        }

        void loadCreatedEvent();

        return () => controller.abort();

    }, [
        createdEventId,
        authLoading,
        user,
        router,
    ]);    

    // Require confirmation again if cart contents change
    useEffect(() => {
        setConfirmed(false);
    }, [items]);

    // Select an event
    function selectEvent(event: EventRecord) {
        setSelectedEvent(event);
        setConfirmed(false);
        setAssignmentError("");
        setCreatedEventError("");
    }

async function handleAssignment() {
    if (
        !selectedEvent ||
        !confirmed ||
        totalItems === 0 ||
        cartLoading ||
        loadingCreatedEvent ||
        cartError ||
        updating ||
        submittingRef.current
    ) {
        return;
    }
        submittingRef.current = true;
        setSubmitting(true);
        setAssignmentError("");

        try {
            await finalizeCart(selectedEvent.id);

            // Navigate only after the transfer succeeds
            router.replace(`/events/${selectedEvent.id}`);

        } catch (err) {
            setAssignmentError(
                err instanceof Error
                    ? err.message
                    : "Failed to assign inventory."
            );

            setConfirmed(false);
            submittingRef.current = false;
            setSubmitting(false);
        }
    }

    if (authLoading || !user || user.must_change_password) {
        return <p className="p-8">Checking access...</p>;
    }

    const busy =
        submitting ||
        updating ||
        loadingCreatedEvent;

    return (
        <div className="mx-auto w-full max-w-7xl px-6 py-10">

            {/* Back navigation */}
            <Link
                href="/cart"
                className="text-sm text-gray-400 hover:text-white"
            >
                ← Back to Cart
            </Link>

            {/* Page heading */}
            <div className="mt-6">

                <h1 className="text-3xl font-semibold">
                    Assign Inventory to Event
                </h1>

                <p className="mt-2 text-gray-400">
                    Select the event that will receive the items
                    in your cart.
                </p>

            </div>

            {/* Cart loading state */}
            {cartLoading && !submitting && (
                <p className="mt-8 text-gray-400">
                    Loading cart...
                </p>
            )}

            {/* Cart retrieval error */}
            {cartError && !assignmentError && !submitting && (
                <div
                    role="alert"
                    className="mt-6 rounded-lg border border-red-900 bg-red-950/30 p-4"
                >
                    <p className="text-sm text-red-400">
                        {cartError}
                    </p>

                    <button
                        type="button"
                        disabled={busy || cartLoading}
                        onClick={() => void refreshCart()}
                        className="mt-2 text-sm text-gray-300 underline"
                    >
                        Refresh Cart
                    </button>
                </div>
            )}

            {/* Empty cart */}
            {!cartLoading &&
                !cartError &&
                !submitting &&
                totalItems === 0 && (

                <div className="mt-8 rounded-xl border border-gray-800 bg-zinc-950 p-8 text-center">

                    <h2 className="text-xl font-semibold">
                        Your cart is empty
                    </h2>

                    <p className="mt-2 text-sm text-gray-400">
                        Add inventory items before assigning
                        them to an event.
                    </p>

                    <Link
                        href="/inventory"
                        className="mt-5 inline-block rounded-lg bg-white px-5 py-3 text-sm font-medium text-black hover:bg-gray-200"
                    >
                        Browse Inventory
                    </Link>

                </div>
            )}

            {/* Assignment interface */}
            {(totalItems > 0 || submitting) && (
                <div className="mt-8 grid grid-cols-1 items-start gap-6 xl:grid-cols-3">

                    {/* Event selection */}
                    <div className="space-y-5 xl:col-span-2">

                        <div className="flex flex-wrap items-center justify-between gap-4">

                            <h2 className="text-xl font-semibold">
                                Select an Event
                            </h2>

                            <button
                                type="button"
                                disabled={busy || cartLoading || !!cartError}
                                onClick={() =>
                                    router.push("/events/new?from=cart")
                                }
                                className="rounded-lg border border-gray-700 px-4 py-2 text-sm text-gray-300 hover:bg-zinc-800 disabled:opacity-50"
                            >
                                + Create New Event
                            </button>

                        </div>

                        {/* Newly created event retrieval */}
                        {loadingCreatedEvent && (
                            <p className="text-sm text-gray-400">
                                Retrieving your newly created event...
                            </p>
                        )}

                        {createdEventError && (
                            <div
                                role="alert"
                                className="rounded-lg border border-red-900 bg-red-950/30 p-4"
                            >
                                <p className="text-sm text-red-400">
                                    {createdEventError}
                                </p>

                                <p className="mt-2 text-sm text-gray-400">
                                    You can still select an event manually below.
                                    Your cart has not been changed.
                                </p>
                            </div>
                        )}

                        {/* Search and status filter */}
                        <div className="flex flex-col gap-3 sm:flex-row">

                            <input
                                type="search"
                                aria-label="Search events"
                                placeholder="Search events..."
                                value={search}
                                maxLength={200}
                                disabled={busy}
                                onChange={(e) => {
                                    setSearch(e.target.value);
                                    setSelectedEvent(null);
                                    setConfirmed(false);
                                }}
                                className="min-w-0 flex-1 rounded-lg border border-gray-700 bg-zinc-950 px-4 py-3 text-sm"
                            />

                            <select
                                aria-label="Event status"
                                value={status}
                                disabled={busy}
                                onChange={(e) => {
                                    setStatus(
                                        e.target.value as EligibleStatus
                                    );
                                    setOffset(0);
                                    setSelectedEvent(null);
                                    setConfirmed(false);
                                }}
                                className="rounded-lg border border-gray-700 bg-zinc-950 px-4 py-3 text-sm scheme-dark"
                            >
                                <option value="draft">
                                    Draft Events
                                </option>

                                <option value="active">
                                    Active Events
                                </option>
                            </select>

                        </div>

                        {/* Events loading state */}
                        {loading && (
                            <p className="text-sm text-gray-400">
                                Loading events...
                            </p>
                        )}

                        {/* Events retrieval error */}
                        {!loading && loadError && (
                            <div
                                role="alert"
                                className="rounded-lg border border-red-900 bg-red-950/30 p-4"
                            >
                                <p className="text-sm text-red-400">
                                    {loadError}
                                </p>

                                <button
                                    type="button"
                                    disabled={busy}
                                    onClick={() =>
                                        setRefreshKey((key) => key + 1)
                                    }
                                    className="mt-2 text-sm text-gray-300 underline"
                                >
                                    Try Again
                                </button>
                            </div>
                        )}

                        {/* No eligible events */}
                        {!loading &&
                            !loadError &&
                            events.length === 0 && (

                            <div className="rounded-xl border border-gray-800 bg-zinc-950 p-8 text-center">

                                <h3 className="font-medium">
                                    No matching events
                                </h3>

                                <p className="mt-2 text-sm text-gray-400">
                                    Try another search or event status.
                                </p>

                            </div>
                        )}

                        {/* Event cards */}
                        {!loading &&
                            !loadError &&
                            events.length > 0 && (

                            <>

                                <p className="text-sm text-gray-500">
                                    Showing {offset + 1}–
                                    {offset + events.length} of {total} events
                                </p>

                                <div className="space-y-3">

                                    {events.map((event) => {
                                        const selected =
                                            selectedEvent?.id === event.id;

                                        return (
                                            <button
                                                key={event.id}
                                                type="button"
                                                aria-pressed={selected}
                                                disabled={busy}
                                                onClick={() =>
                                                    selectEvent(event)
                                                }
                                                className={`w-full rounded-xl border p-5 text-left transition-colors ${
                                                    selected
                                                        ? "border-blue-500 bg-blue-950/20"
                                                        : "border-gray-800 bg-zinc-950 hover:border-gray-600"
                                                } disabled:opacity-60`}
                                            >

                                                <div className="flex items-start justify-between gap-3">

                                                    <div className="min-w-0">

                                                        <h3 className="break-words font-semibold">
                                                            {event.name}
                                                        </h3>

                                                        <p className="mt-1 text-sm text-gray-400">
                                                            {event.location || "Location not specified"}
                                                        </p>

                                                    </div>

                                                    <div className="flex shrink-0 items-center gap-3">

                                                        <span
                                                            className={`rounded-full px-3 py-1 text-xs capitalize ${
                                                                event.status === "active"
                                                                    ? "bg-green-950 text-green-400"
                                                                    : "bg-zinc-800 text-gray-300"
                                                            }`}
                                                        >
                                                            {event.status}
                                                        </span>

                                                        <span
                                                            className={`flex h-5 w-5 items-center justify-center rounded-full border ${
                                                                selected
                                                                    ? "border-blue-500 bg-blue-500"
                                                                    : "border-gray-600"
                                                            }`}
                                                        >
                                                            {selected && (
                                                                <span className="h-2 w-2 rounded-full bg-white" />
                                                            )}
                                                        </span>

                                                    </div>

                                                </div>

                                                {/* Event scheduling */}
                                                <div className="mt-5 grid grid-cols-1 gap-4 sm:grid-cols-3">

                                                    <div>
                                                        <p className="text-xs text-gray-500">
                                                            Delivery Date
                                                        </p>

                                                        <p className="mt-1 text-sm">
                                                            {formatDate(event.delivery_date)}
                                                        </p>
                                                    </div>

                                                    <div>
                                                        <p className="text-xs text-gray-500">
                                                            Event Date
                                                        </p>

                                                        <p className="mt-1 text-sm">
                                                            {formatDate(event.event_date)}
                                                        </p>
                                                    </div>

                                                    <div>
                                                        <p className="text-xs text-gray-500">
                                                            Pickup Date
                                                        </p>

                                                        <p className="mt-1 text-sm">
                                                            {formatDate(event.pickup_date)}
                                                        </p>
                                                    </div>

                                                </div>

                                                <p className="mt-4 border-t border-gray-800 pt-3 text-xs text-gray-400">
                                                    {event.item_count} currently assigned inventory{" "}
                                                    {event.item_count === 1
                                                        ? "item"
                                                        : "items"}
                                                </p>

                                            </button>
                                        );
                                    })}

                                </div>

                                {/* Pagination */}
                                <div className="flex items-center justify-between gap-3">

                                    <button
                                        type="button"
                                        disabled={offset === 0 || busy}
                                        onClick={() =>
                                            setOffset((value) =>
                                                Math.max(0, value - PAGE_SIZE)
                                            )
                                        }
                                        className="rounded-lg border border-gray-700 px-4 py-2 text-sm disabled:opacity-40"
                                    >
                                        Previous
                                    </button>

                                    <button
                                        type="button"
                                        disabled={
                                            offset + PAGE_SIZE >= total ||
                                            busy
                                        }
                                        onClick={() =>
                                            setOffset((value) =>
                                                value + PAGE_SIZE
                                            )
                                        }
                                        className="rounded-lg border border-gray-700 px-4 py-2 text-sm disabled:opacity-40"
                                    >
                                        Next
                                    </button>

                                </div>

                            </>
                        )}

                    </div>

                    {/* Assignment summary */}
                    <div className="rounded-xl border border-gray-800 bg-zinc-950 p-6 xl:sticky xl:top-10">

                        <h2 className="text-xl font-semibold">
                            Assignment Summary
                        </h2>

                        <div className="mt-6 space-y-4">

                            <div className="flex justify-between gap-3 text-sm">
                                <span className="text-gray-400">
                                    Unique Items
                                </span>

                                <span className="font-medium">
                                    {totalItems}
                                </span>
                            </div>

                            <div className="flex justify-between gap-3 text-sm">
                                <span className="text-gray-400">
                                    Total Quantity
                                </span>

                                <span className="font-medium">
                                    {totalQuantity}
                                </span>
                            </div>

                        </div>

                        {/* Inventory preview */}
                        <div className="mt-5 max-h-56 space-y-3 overflow-y-auto border-t border-gray-800 pt-5">

                            {items.map((item) => (
                                <div
                                    key={item.id}
                                    className="flex justify-between gap-3 text-sm"
                                >
                                    <span className="break-words text-gray-300">
                                        {item.name}
                                    </span>

                                    <span className="shrink-0 text-gray-400">
                                        ×{item.quantity}
                                    </span>
                                </div>
                            ))}

                        </div>

                        {/* Selected event */}
                        <div className="mt-6 border-t border-gray-800 pt-5">

                            <p className="text-sm text-gray-500">
                                Selected Event
                            </p>

                            {selectedEvent ? (
                                <div className="mt-3 rounded-lg border border-blue-900 bg-blue-950/20 p-3">

                                    <p className="break-words text-sm font-medium">
                                        {selectedEvent.name}
                                    </p>

                                    <p className="mt-1 text-xs text-gray-400">
                                        {formatDate(selectedEvent.event_date)}
                                    </p>

                                </div>
                            ) : (
                                <p className="mt-2 text-sm text-gray-400">
                                    No event selected.
                                </p>
                            )}

                        </div>

                        {/* Confirmation */}
                        {selectedEvent && (
                            <label className="mt-5 flex cursor-pointer items-start gap-3">

                                <input
                                    type="checkbox"
                                    checked={confirmed}
                                    disabled={busy || cartLoading}
                                    onChange={(e) =>
                                        setConfirmed(e.target.checked)
                                    }
                                    className="mt-1 h-4 w-4 shrink-0 accent-blue-500"
                                />

                                <span className="text-sm text-gray-300">
                                    I confirm that these inventory
                                    items should be assigned to the
                                    selected event.
                                </span>

                            </label>
                        )}

                        {/* Assignment error */}
                        {assignmentError && (
                            <div
                                role="alert"
                                className="mt-5 rounded-lg border border-red-900 bg-red-950/30 p-3"
                            >
                                <p className="text-sm text-red-400">
                                    {assignmentError}
                                </p>

                                <button
                                    type="button"
                                    disabled={busy || cartLoading}
                                    onClick={() => {
                                        setAssignmentError("");
                                        setConfirmed(false);
                                        void refreshCart();
                                    }}
                                    className="mt-2 text-sm text-gray-300 underline"
                                >
                                    Refresh Cart
                                </button>
                            </div>
                        )}

                        {/* Assignment button */}
                        <button
                            type="button"
                            onClick={() => void handleAssignment()}
                            disabled={
                                !selectedEvent ||
                                !confirmed ||
                                totalItems === 0 ||
                                cartLoading ||
                                !!cartError ||
                                loading ||
                                !!loadError ||
                                busy
                            }
                            className="mt-6 w-full rounded-lg bg-white px-5 py-3 text-sm font-medium text-black hover:bg-gray-200 disabled:cursor-not-allowed disabled:opacity-40"
                        >
                            {submitting
                                ? "Assigning Inventory..."
                                : "Confirm Assignment"}
                        </button>

                        <p className="mt-3 text-xs leading-relaxed text-gray-500">
                            Successfully transferred items will
                            be removed from your personal cart.
                            This does not deduct warehouse stock.
                        </p>

                    </div>

                </div>
            )}

        </div>
    );
}
export default function AssignCartPage() {
    return (
        <Suspense
            fallback={
                <p className="p-8">
                    Loading assignment page...
                </p>
            }
        >
            <AssignCartContent />
        </Suspense>
    );
}