"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import Link from "next/link";

import { useAuth } from "../../context/AuthContext";

type EventStatus = "draft" | "active" | "completed" | "cancelled";

type EventRecord = {
    id: string;
    name: string;
    description: string | null;
    location: string | null;
    delivery_date: string | null;
    event_date: string | null;
    pickup_date: string | null;    
    status: EventStatus;
    created_by: string;
    created_by_name: string;
    created_at: string;
    updated_at: string;
    item_count: number;
};

type EventsResponse = {
    total: number;
    limit: number;
    offset: number;
    events: EventRecord[];
};

const EVENTS_PER_PAGE = 24;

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

export default function EventsPage() {
    const { user, loading: authLoading } = useAuth();
    const router = useRouter();

    // Event directory state
    const [events, setEvents] = useState<EventRecord[]>([]);
    const [total, setTotal] = useState(0);
    const [loading, setLoading] = useState(true);
    const [error, setError] = useState("");

    // Search, filters, and pagination
    const [search, setSearch] = useState("");
    const [debouncedSearch, setDebouncedSearch] = useState("");
    const [status, setStatus] = useState("");
    const [page, setPage] = useState(1);
    const [refreshKey, setRefreshKey] = useState(0);

    const totalPages = Math.max(
        1,
        Math.ceil(total / EVENTS_PER_PAGE)
    );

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
            setPage(1);
        }, 350);

        return () => clearTimeout(timeout);
    }, [search]);

    // Retrieve events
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
                setError("");

                const params = new URLSearchParams({
                    limit: String(EVENTS_PER_PAGE),
                    offset: String(
                        (page - 1) * EVENTS_PER_PAGE
                    ),
                });

                if (debouncedSearch) {
                    params.set("search", debouncedSearch);
                }

                if (status) {
                    params.set("status", status);
                }

                const response = await fetch(
                    `http://localhost:8000/events?${params.toString()}`,
                    {
                        credentials: "include",
                        signal: controller.signal,
                    }
                );

                if (!response.ok) {
                    throw new Error(
                        `Failed to retrieve events: ${response.status}`
                    );
                }

                const data: EventsResponse =
                    await response.json();

                if (!controller.signal.aborted) {
                    setEvents(data.events);
                    setTotal(data.total);
                }
            } catch (err) {
                if (!controller.signal.aborted) {
                    setError(
                        err instanceof Error
                            ? err.message
                            : "Failed to load events."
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
        page,
        refreshKey,
    ]);

    if (authLoading || !user || user.must_change_password) {
        return <p className="p-8">Checking access...</p>;
    }

    return (
        <div className="mx-auto w-full max-w-7xl px-6 py-10">

            {/* Page heading */}
            <div className="flex flex-wrap items-start justify-between gap-4">

                <div>
                    <h1 className="text-3xl font-semibold">
                        Events
                    </h1>

                    <p className="mt-2 text-gray-400">
                        Manage events and their inventory requirements.
                    </p>
                </div>

                <Link
                    href="/events/new"
                    className="rounded-lg bg-white px-5 py-3 text-sm font-medium text-black hover:bg-gray-200"
                >
                    + New Event
                </Link>

            </div>

            {/* Search and filters */}
            <div className="mt-8 flex flex-col gap-4 sm:flex-row">

                <input
                    type="search"
                    aria-label="Search events"
                    placeholder="Search events..."
                    value={search}
                    maxLength={200}
                    onChange={(e) => setSearch(e.target.value)}
                    className="min-w-0 flex-1 rounded-lg border border-gray-700 bg-zinc-950 px-4 py-3 text-sm"
                />

                <select
                    aria-label="Filter by event status"
                    value={status}
                    onChange={(e) => {
                        setStatus(e.target.value);
                        setPage(1);
                    }}
                    className="rounded-lg border border-gray-700 bg-zinc-950 px-4 py-3 text-sm sm:w-48"
                >
                    <option value="">All statuses</option>
                    <option value="draft">Draft</option>
                    <option value="active">Active</option>
                    <option value="completed">Completed</option>
                    <option value="cancelled">Cancelled</option>
                </select>

            </div>

            {/* Loading state */}
            {loading && (
                <p className="mt-8 text-gray-400">
                    Loading events...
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

            {/* Empty state */}
            {!loading && !error && events.length === 0 && (
                <div className="mt-8 rounded-xl border border-gray-800 bg-zinc-950 px-6 py-16 text-center">

                    <h2 className="text-xl font-semibold">
                        No events found
                    </h2>

                    <p className="mt-2 text-gray-400">
                        {debouncedSearch || status
                            ? "Try changing your search or filters."
                            : "Create an event to get started."}
                    </p>

                    {(debouncedSearch || status) ? (
                        <button
                            type="button"
                            onClick={() => {
                                setSearch("");
                                setDebouncedSearch("");
                                setStatus("");
                                setPage(1);
                            }}
                            className="mt-6 rounded-lg border border-gray-700 px-5 py-3 text-sm hover:bg-zinc-800"
                        >
                            Clear Filters
                        </button>
                    ) : (
                        <Link
                            href="/events/new"
                            className="mt-6 inline-block rounded-lg bg-white px-5 py-3 text-sm font-medium text-black hover:bg-gray-200"
                        >
                            Create Event
                        </Link>
                    )}

                </div>
            )}

            {/* Event directory */}
            {!loading && !error && events.length > 0 && (
                <div className="mt-6">

                    <p className="mb-4 text-sm text-gray-400">
                        Showing {(page - 1) * EVENTS_PER_PAGE + 1}
                        {"–"}
                        {Math.min(page * EVENTS_PER_PAGE, total)}
                        {" of "}
                        {total} events
                    </p>

                    <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">

                        {events.map((event) => (
                            <Link
                                key={event.id}
                                href={`/events/${event.id}`}
                                className="flex flex-col rounded-xl border border-gray-800 bg-zinc-950 p-5 transition-colors hover:border-gray-600"
                            >

                                {/* Event name and status */}
                                <div className="flex items-start justify-between gap-4">

                                    <h2 className="min-w-0 break-words text-lg font-semibold text-white">
                                        {event.name}
                                    </h2>

                                    <span
                                        className={`shrink-0 rounded-full px-3 py-1 text-xs font-medium capitalize ${
                                            STATUS_STYLES[event.status]
                                        }`}
                                    >
                                        {event.status}
                                    </span>

                                </div>

                                {event.description && (
                                    <p className="mt-3 line-clamp-2 text-sm text-gray-400">
                                        {event.description}
                                    </p>
                                )}

                                {/* Event information */}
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

                                    <div className="sm:col-span-2">
                                        <p className="text-xs text-gray-500">
                                            Location
                                        </p>

                                        <p className="mt-1 break-words text-sm">
                                            {event.location ?? "Not specified"}
                                        </p>
                                    </div>

                                    <div>
                                        <p className="text-xs text-gray-500">
                                            Created By
                                        </p>

                                        <p className="mt-1 text-sm">
                                            {event.created_by_name}
                                        </p>
                                    </div>
                                </div>

                                {/* Event footer */}
                                <div className="mt-auto pt-5">
                                    <div className="flex items-center justify-between gap-3 border-t border-gray-800 pt-4">

                                        <span className="text-sm text-gray-400">
                                            {event.item_count}{" "}
                                            {event.item_count === 1
                                                ? "inventory item"
                                                : "inventory items"}
                                        </span>

                                        <span className="text-sm font-medium text-white">
                                            View Event →
                                        </span>

                                    </div>
                                </div>

                            </Link>
                        ))}

                    </div>

                    {/* Pagination */}
                    {totalPages > 1 && (
                        <div className="mt-8 flex items-center justify-center gap-4">

                            <button
                                type="button"
                                disabled={page <= 1}
                                onClick={() =>
                                    setPage((current) => current - 1)
                                }
                                className="rounded-lg border border-gray-700 px-4 py-2 text-sm hover:bg-zinc-800 disabled:opacity-40"
                            >
                                Previous
                            </button>

                            <span className="text-sm text-gray-400">
                                Page {page} of {totalPages}
                            </span>

                            <button
                                type="button"
                                disabled={page >= totalPages}
                                onClick={() =>
                                    setPage((current) => current + 1)
                                }
                                className="rounded-lg border border-gray-700 px-4 py-2 text-sm hover:bg-zinc-800 disabled:opacity-40"
                            >
                                Next
                            </button>

                        </div>
                    )}

                </div>
            )}

        </div>
    );
}