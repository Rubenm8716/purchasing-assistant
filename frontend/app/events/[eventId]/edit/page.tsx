"use client";

import {
    Suspense,
    useEffect,
    useRef,
    useState,
    type FormEvent,
} from "react";

import { useParams, useRouter } from "next/navigation";
import Link from "next/link";

import { useAuth } from "../../../../context/AuthContext";

const INPUT_STYLE =
    "mt-2 w-full rounded-lg border border-gray-700 bg-zinc-900 px-4 py-3 text-sm disabled:opacity-50";

const LABEL_STYLE = "text-sm text-gray-400";

type EventDetails = {
    id: string;
    name: string;
    description: string | null;
    location: string | null;
    delivery_date: string | null;
    event_date: string | null;
    pickup_date: string | null;
    instructions: string | null;
};

function EditEventContent() {
    const { user, loading: authLoading } = useAuth();
    const router = useRouter();
    const { eventId } = useParams<{ eventId: string }>();

    // Original event
    const [event, setEvent] = useState<EventDetails | null>(null);

    // Event form state
    const [name, setName] = useState("");
    const [description, setDescription] = useState("");
    const [location, setLocation] = useState("");
    const [deliveryDate, setDeliveryDate] = useState("");
    const [eventDate, setEventDate] = useState("");
    const [pickupDate, setPickupDate] = useState("");
    const [instructions, setInstructions] = useState("");

    // Loading and submission state
    const [loading, setLoading] = useState(true);
    const [loadError, setLoadError] = useState("");
    const [error, setError] = useState("");
    const [submitting, setSubmitting] = useState(false);
    const [refreshKey, setRefreshKey] = useState(0);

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

    // Retrieve existing event information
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
                setLoadError("");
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

                if (controller.signal.aborted) return;

                // Store original event
                setEvent(data);

                // Populate form fields
                setName(data.name);
                setDescription(data.description ?? "");
                setLocation(data.location ?? "");
                setDeliveryDate(data.delivery_date ?? "");
                setEventDate(data.event_date ?? "");
                setPickupDate(data.pickup_date ?? "");
                setInstructions(data.instructions ?? "");

            } catch (err) {
                if (!controller.signal.aborted) {
                    setEvent(null);

                    setLoadError(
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

    // Normalize current form values
    const formValues = {
        name: name.trim(),
        description: description.trim() || null,
        location: location.trim() || null,
        delivery_date: deliveryDate || null,
        event_date: eventDate || null,
        pickup_date: pickupDate || null,
        instructions: instructions.trim() || null,
    };

    // Identify fields that have changed
    const changes = event
        ? Object.fromEntries(
            Object.entries(formValues).filter(
                ([key, value]) =>
                    event[key as keyof typeof formValues] !== value
            )
        )
        : {};

    const hasChanges = Object.keys(changes).length > 0;

    // Update event
    async function handleSubmit(e: FormEvent<HTMLFormElement>) {
        e.preventDefault();

        if (submittingRef.current || !event || !hasChanges) return;

        setError("");

        if (!name.trim()) {
            setError("Event name is required.");
            return;
        }

        // Validate event dates
        if (
            deliveryDate &&
            eventDate &&
            deliveryDate > eventDate
        ) {
            setError(
                "Delivery date cannot be after the event date."
            );
            return;
        }

        if (
            eventDate &&
            pickupDate &&
            pickupDate < eventDate
        ) {
            setError(
                "Pickup date cannot be before the event date."
            );
            return;
        }

        if (
            deliveryDate &&
            pickupDate &&
            pickupDate < deliveryDate
        ) {
            setError(
                "Pickup date cannot be before the delivery date."
            );
            return;
        }

        submittingRef.current = true;
        setSubmitting(true);

        try {
            const response = await fetch(
                `http://localhost:8000/events/${eventId}`,
                {
                    method: "PATCH",
                    credentials: "include",
                    headers: {
                        "Content-Type": "application/json",
                    },
                    body: JSON.stringify(changes),
                }
            );

            if (!response.ok) {
                const data = await response.json().catch(() => null);

                throw new Error(
                    typeof data?.detail === "string"
                        ? data.detail
                        : `Failed to update event: ${response.status}`
                );
            }

            // Return to event details
            router.replace(`/events/${eventId}`);

        } catch (err) {
            setError(
                err instanceof Error
                    ? err.message
                    : "Failed to update event."
            );

            submittingRef.current = false;
            setSubmitting(false);
        }
    }

    if (authLoading || !user || user.must_change_password) {
        return <p className="p-8">Checking access...</p>;
    }

    return (
        <div className="mx-auto w-full max-w-4xl px-6 py-10">

            {/* Back navigation */}
            <Link
                href={`/events/${eventId}`}
                className="text-sm text-gray-400 hover:text-white"
            >
                ← Back to Event
            </Link>

            {/* Page heading */}
            <div className="mt-6">

                <h1 className="text-3xl font-semibold">
                    Edit Event
                </h1>

                <p className="mt-2 text-gray-400">
                    Update the event information and warehouse requirements.
                </p>

            </div>

            {/* Loading state */}
            {loading && (
                <p className="mt-8 text-gray-400">
                    Loading event...
                </p>
            )}

            {/* Loading error */}
            {!loading && loadError && (
                <div
                    role="alert"
                    className="mt-6 rounded-lg border border-red-900 bg-red-950/30 p-4"
                >
                    <p className="text-sm text-red-400">
                        {loadError}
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

            {/* Edit event form */}
            {!loading && !loadError && event && (
                <form
                    onSubmit={handleSubmit}
                    className="mt-8 space-y-6"
                >

                    {/* Event information */}
                    <div className="rounded-xl border border-gray-800 bg-zinc-950 p-6">

                        <h2 className="text-xl font-semibold">
                            Event Information
                        </h2>

                        <div className="mt-6 space-y-5">

                            {/* Event name */}
                            <div>
                                <label
                                    htmlFor="event-name"
                                    className={LABEL_STYLE}
                                >
                                    Event Name *
                                </label>

                                <input
                                    id="event-name"
                                    type="text"
                                    value={name}
                                    onChange={(e) =>
                                        setName(e.target.value)
                                    }
                                    maxLength={200}
                                    required
                                    disabled={submitting}
                                    className={INPUT_STYLE}
                                />
                            </div>

                            {/* Description */}
                            <div>
                                <label
                                    htmlFor="event-description"
                                    className={LABEL_STYLE}
                                >
                                    Description
                                </label>

                                <textarea
                                    id="event-description"
                                    value={description}
                                    onChange={(e) =>
                                        setDescription(e.target.value)
                                    }
                                    placeholder="Brief description of the event..."
                                    maxLength={5000}
                                    rows={4}
                                    disabled={submitting}
                                    className={INPUT_STYLE}
                                />
                            </div>

                            {/* Location */}
                            <div>
                                <label
                                    htmlFor="event-location"
                                    className={LABEL_STYLE}
                                >
                                    Location
                                </label>

                                <input
                                    id="event-location"
                                    type="text"
                                    value={location}
                                    onChange={(e) =>
                                        setLocation(e.target.value)
                                    }
                                    placeholder="Event address or venue"
                                    maxLength={500}
                                    disabled={submitting}
                                    className={INPUT_STYLE}
                                />
                            </div>

                            {/* Delivery, event, and pickup dates */}
                            <div className="grid grid-cols-1 gap-5 sm:grid-cols-3">

                                <div>
                                    <label
                                        htmlFor="delivery-date"
                                        className={LABEL_STYLE}
                                    >
                                        Delivery Date
                                    </label>

                                    <input
                                        id="delivery-date"
                                        type="date"
                                        value={deliveryDate}
                                        max={eventDate || pickupDate || undefined}
                                        onChange={(e) =>
                                            setDeliveryDate(e.target.value)
                                        }
                                        disabled={submitting}
                                        className={`${INPUT_STYLE} scheme-dark`}
                                    />
                                </div>

                                <div>
                                    <label
                                        htmlFor="event-date"
                                        className={LABEL_STYLE}
                                    >
                                        Event Date
                                    </label>

                                    <input
                                        id="event-date"
                                        type="date"
                                        value={eventDate}
                                        min={deliveryDate || undefined}
                                        max={pickupDate || undefined}
                                        onChange={(e) =>
                                            setEventDate(e.target.value)
                                        }
                                        disabled={submitting}
                                        className={`${INPUT_STYLE} scheme-dark`}
                                    />
                                </div>

                                <div>
                                    <label
                                        htmlFor="pickup-date"
                                        className={LABEL_STYLE}
                                    >
                                        Pickup Date
                                    </label>

                                    <input
                                        id="pickup-date"
                                        type="date"
                                        value={pickupDate}
                                        min={eventDate || deliveryDate || undefined}
                                        onChange={(e) =>
                                            setPickupDate(e.target.value)
                                        }
                                        disabled={submitting}
                                        className={`${INPUT_STYLE} scheme-dark`}
                                    />
                                </div>

                            </div>

                        </div>

                    </div>

                    {/* Warehouse instructions */}
                    <div className="rounded-xl border border-gray-800 bg-zinc-950 p-6">

                        <h2 className="text-xl font-semibold">
                            Warehouse Instructions
                        </h2>

                        <p className="mt-2 text-sm text-gray-400">
                            General instructions for preparing inventory
                            for this event.
                        </p>

                        <textarea
                            aria-label="Warehouse instructions"
                            value={instructions}
                            onChange={(e) =>
                                setInstructions(e.target.value)
                            }
                            placeholder="Special preparation, packaging, or pickup instructions..."
                            maxLength={5000}
                            rows={5}
                            disabled={submitting}
                            className={INPUT_STYLE}
                        />

                    </div>

                    {/* Submission error */}
                    {error && (
                        <div
                            role="alert"
                            className="rounded-lg border border-red-900 bg-red-950/30 p-4"
                        >
                            <p className="text-sm text-red-400">
                                {error}
                            </p>
                        </div>
                    )}

                    {/* Form actions */}
                    <div className="flex flex-wrap items-center justify-between gap-4">

                        <p className="text-sm text-gray-500">
                            {hasChanges
                                ? "You have unsaved changes."
                                : "No changes to save."}
                        </p>

                        <div className="flex items-center gap-3">

                            <button
                                type="button"
                                disabled={submitting}
                                onClick={() =>
                                    router.push(`/events/${eventId}`)
                                }
                                className="rounded-lg border border-gray-700 px-5 py-3 text-sm text-gray-300 hover:bg-zinc-800 disabled:opacity-50"
                            >
                                Cancel
                            </button>

                            <button
                                type="submit"
                                disabled={
                                    submitting ||
                                    !name.trim() ||
                                    !hasChanges
                                }
                                className="rounded-lg bg-white px-5 py-3 text-sm font-medium text-black hover:bg-gray-200 disabled:opacity-50"
                            >
                                {submitting
                                    ? "Saving Changes..."
                                    : "Save Changes"}
                            </button>

                        </div>

                    </div>

                </form>
            )}

        </div>
    );
}

export default function EditEventPage() {
    return (
        <Suspense fallback={<p className="p-8">Loading event...</p>}>
            <EditEventContent />
        </Suspense>
    );
}