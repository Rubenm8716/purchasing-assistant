"use client";

import { Suspense, useEffect, useState } from "react";
import { useParams, useRouter } from "next/navigation";
import { useAuth } from "../../../context/AuthContext";

import { useCart } from "../../../context/CartContext";

import InventoryPhoto from "../../../components/InventoryPhoto";

import Link from "next/link";
import { Damion } from "next/font/google";

type InventoryCategory = {
    id: string;
    name: string;
};

type InventoryItemDetails = {
    id: string;
    name: string;
    description: string | null;
    occasion: string | null;
    colors: string | null;
    size: string | null;
    quantity: number | null;
    price: number | null;
    categories: InventoryCategory[];
};

type InventoryPhotoRecord = {
    id: string;
    download_status: string;
    display_order: number;
};

type InventoryPhotosResponse = {
    item_id: string;
    total: number;
    photos: InventoryPhotoRecord[];
};

function InventoryItemContent() {
    const { user, loading: authLoading } = useAuth();
    const router = useRouter();
    const params = useParams<{ itemId: string }>();

    const itemId = params.itemId;

    const {
        addItem,
        updating,
        error: cartError,
        refreshCart,
    } = useCart();    

    // Inventory item state
    const [item, setItem] = useState<InventoryItemDetails | null>(null);
    const [photos, setPhotos] = useState<InventoryPhotoRecord[]>([]);
    const [loading, setLoading] = useState(true);
    const [error, setError] = useState("");

    // Shopping cart state
    const [cartQuantity, setCartQuantity] = useState(1);
    const [cartNotes, setCartNotes] = useState("");
    const [cartMessage, setCartMessage] = useState("");
    const [cartActionError, setCartActionError] = useState("");

    // Photograph selection
    const [selectedPhotoId, setSelectedPhotoId] = useState<string | null>(null);

    // Add inventory item to shopping cart
    async function handleAddToCart() {
        if (!item || updating) return;

        setCartMessage("");
        setCartActionError("");

        if (!Number.isSafeInteger(cartQuantity) || cartQuantity < 1) {
            setCartActionError("Please enter a valid quantity.");
            return;
        }

        try {
            await addItem({
                inventory_item_id: item.id,
                quantity: cartQuantity,
                notes: cartNotes.trim() || null,
            });

            setCartMessage(
                `Added ${cartQuantity} × ${item.name} to your cart.`
            );

            setCartQuantity(1);
            setCartNotes("");
        } catch (err) {
            setCartActionError(
                err instanceof Error
                    ? err.message
                    : "Failed to add item to cart."
            );
        }
    }

    // Verify authentication
    useEffect(() => {
        if (authLoading) return;

        if (!user) {
            router.replace("/login");
        } else if (user.must_change_password) {
            router.replace("/change-password");
        }
    }, [authLoading, user, router]);

    // Retrieve inventory item details and photographs
    useEffect(() => {
        if (authLoading || !user || user.must_change_password || !itemId) {
            return;
        }

        let cancelled = false;

        async function loadInventoryItem() {
            try {
                setLoading(true);
                setError("");

                const [itemResponse, photosResponse] = await Promise.all([
                    fetch(
                        `http://localhost:8000/inventory/${itemId}`,
                        { credentials: "include" }
                    ),
                    fetch(
                        `http://localhost:8000/inventory/${itemId}/photos`,
                        { credentials: "include" }
                    ),
                ]);

                if (itemResponse.status === 404) {
                    throw new Error("Inventory item not found.");
                }

                if (!itemResponse.ok) {
                    throw new Error(`Item request failed: ${itemResponse.status}`);
                }

                if (!photosResponse.ok) {
                    throw new Error(`Photos request failed: ${photosResponse.status}`);
                }

                const itemData: InventoryItemDetails = await itemResponse.json();
                const photosData: InventoryPhotosResponse = await photosResponse.json();

                if (!cancelled) {
                    setItem(itemData);
                    setPhotos(photosData.photos);

                    const firstAvailablePhoto = photosData.photos.find(
                        (photo) => photo.download_status === "downloaded"
                    );

                    setSelectedPhotoId(firstAvailablePhoto?.id ?? null);
                }
            } catch (err) {
                if (!cancelled) {
                    setError(
                        err instanceof Error
                            ? err.message
                            : "Failed to load inventory item."
                    );
                }
            } finally {
                if (!cancelled) {
                    setLoading(false);
                }
            }
        }

        void loadInventoryItem();

        return () => {
            cancelled = true;
        };
    }, [authLoading, user, itemId]);

    if (authLoading || !user || user.must_change_password) {
        return <p className="p-8">Checking access...</p>;
    }

    const availablePhotos = photos.filter(
        (photo) => photo.download_status === "downloaded"
    );

    return (
        <div className="mx-auto w-full max-w-7xl px-6 py-10">
            <h1 className="text-3xl font-semibold">
                Inventory Item Details
            </h1>
            {/* Temporary data verification */}
            {loading && (
                <p className="mt-6">Loading inventory item...</p>
            )}

            {error && (
                <p role="alert" className="mt-6 text-red-400">
                    {error}
                </p>
            )}

            {!loading && !error && item && (
                <div className="mt-8 space-y-8">

                    {/* Inventory item heading */}
                    <div>
                        <Link
                            href="/inventory"
                            className="text-sm text-gray-400 hover:text-white"
                        >
                            ← Back to Inventory
                        </Link>

                        <h2 className="mt-4 text-3xl font-semibold text-white">
                            {item.name}
                        </h2>

                        {/* Item categories */}
                        <div className="mt-3 flex flex-wrap gap-2">
                            {item.categories.length > 0 ? (
                                item.categories.map((category) => (
                                    <span
                                        key={category.id}
                                        className="rounded-md bg-zinc-800 px-3 py-1 text-sm text-gray-300"
                                    >
                                        {category.name}
                                    </span>
                                ))
                            ) : (
                                <span className="text-sm text-gray-500">
                                    Uncategorized
                                </span>
                            )}
                        </div>
                    </div>

                    <div className="grid grid-cols-1 items-start gap-8 lg:grid-cols-2">

                        {/* Inventory photograph gallery */}
                        <div className="space-y-4">
                            <h3 className="text-xl font-semibold">
                                Photographs
                            </h3>

                            {/* Main photograph */}
                            <div className="overflow-hidden rounded-xl border border-gray-800">
                                <InventoryPhoto
                                    key={selectedPhotoId ?? "no-photo"}
                                    photoId={selectedPhotoId}
                                    itemName={item.name}
                                />
                            </div>

                            {/* Selectable photograph thumbnails */}
                            {availablePhotos.length > 1 && (
                                <div className="flex flex-wrap gap-3">
                                    {availablePhotos.map((photo, index) => (
                                        <button
                                            key={photo.id}
                                            type="button"
                                            onClick={() => setSelectedPhotoId(photo.id)}
                                            aria-label={`View photograph ${index + 1}`}
                                            aria-pressed={selectedPhotoId === photo.id}
                                            className={`w-24 cursor-pointer overflow-hidden rounded-lg border-2 transition-colors ${
                                                selectedPhotoId === photo.id
                                                    ? "border-blue-500"
                                                    : "border-gray-800 hover:border-gray-500"
                                            }`}
                                        >
                                            <InventoryPhoto
                                                photoId={photo.id}
                                                itemName={`${item.name} - Photo ${index + 1}`}
                                            />
                                        </button>
                                    ))}
                                </div>
                            )}

                            {/* Photograph counter */}
                            {availablePhotos.length > 0 && (
                                <p className="text-center text-sm text-gray-400">
                                    Photo{" "}
                                    {availablePhotos.findIndex(
                                        (photo) => photo.id === selectedPhotoId
                                    ) + 1}{" "}
                                    of {availablePhotos.length}
                                </p>
                            )}
                        </div>

                    {/* Item information */}
                    <div className="rounded-xl border border-gray-800 bg-zinc-950 p-6">
                        <h3 className="text-xl font-semibold">
                            Item Information
                        </h3>

                        <div className="mt-6 grid grid-cols-1 gap-6 sm:grid-cols-2">

                            <div>
                                <p className="text-sm text-gray-400">Color</p>
                                <p className="mt-1">
                                    {item.colors ?? "Unknown"}
                                </p>
                            </div>

                            <div>
                                <p className="text-sm text-gray-400">Size</p>
                                <p className="mt-1">
                                    {item.size ?? "Unknown"}
                                </p>
                            </div>

                            <div>
                                <p className="text-sm text-gray-400">Quantity</p>
                                <p className="mt-1">
                                    {item.quantity ?? "Unknown"}
                                </p>
                            </div>

                            <div>
                                <p className="text-sm text-gray-400">Price</p>
                                <p className="mt-1">
                                    {item.price !== null
                                        ? `$${Number(item.price).toFixed(2)}`
                                        : "Not specified"}
                                </p>
                            </div>

                            <div>
                                <p className="text-sm text-gray-400">Occasion</p>
                                <p className="mt-1">
                                    {item.occasion ?? "Not specified"}
                                </p>
                            </div>

                        </div>

                        {/* Item description */}
                        <div className="mt-6 border-t border-gray-800 pt-6">
                            <p className="text-sm text-gray-400">
                                Description
                            </p>

                            <p className="mt-2 whitespace-pre-wrap">
                                {item.description ?? "No description available."}
                            </p>
                        </div>

                        {/* Add to Cart */}
                        <div className="mt-8 space-y-5 border-t border-gray-800 pt-6">
                            <h3 className="text-xl font-semibold">
                                Add to Cart
                            </h3>

                            <div>
                                <label
                                    htmlFor="cart-quantity"
                                    className="text-sm text-gray-400"
                                >
                                    Quantity
                                </label>

                                <div className="mt-2 flex items-center gap-3">
                                    <button
                                        type="button"
                                        disabled={updating || cartQuantity <= 1}
                                        onClick={() =>
                                            setCartQuantity((quantity) =>
                                                Math.max(1, quantity - 1)
                                            )
                                        }
                                        className="h-10 w-10 rounded-lg border border-gray-700 hover:bg-zinc-800 disabled:opacity-40"
                                    >
                                        −
                                    </button>

                                    <input
                                        id="cart-quantity"
                                        type="number"
                                        min={1}
                                        step={1}
                                        value={cartQuantity}
                                        disabled={updating}
                                        onChange={(e) =>
                                            setCartQuantity(Number(e.target.value))
                                        }
                                        className="h-10 w-20 rounded-lg border border-gray-700 bg-zinc-900 text-center"
                                    />

                                    <button
                                        type="button"
                                        disabled={updating}
                                        onClick={() =>
                                            setCartQuantity((quantity) => quantity + 1)
                                        }
                                        className="h-10 w-10 rounded-lg border border-gray-700 hover:bg-zinc-800 disabled:opacity-40"
                                    >
                                        +
                                    </button>
                                </div>
                            </div>

                            {item.quantity !== null && cartQuantity > item.quantity && (
                                <p className="text-sm text-amber-400">
                                    Requested quantity exceeds recorded inventory.
                                </p>
                            )}

                            <div>
                                <label
                                    htmlFor="cart-notes"
                                    className="text-sm text-gray-400"
                                >
                                    Notes (optional)
                                </label>

                                <textarea
                                    id="cart-notes"
                                    value={cartNotes}
                                    disabled={updating}
                                    onChange={(e) => setCartNotes(e.target.value)}
                                    placeholder="Special instructions for this item..."
                                    rows={3}
                                    className="mt-2 w-full rounded-lg border border-gray-700 bg-zinc-900 p-3 text-sm"
                                />
                            </div>

                            <button
                                type="button"
                                onClick={handleAddToCart}
                                disabled={
                                    updating ||
                                    !Number.isSafeInteger(cartQuantity) ||
                                    cartQuantity < 1
                                }
                                className="w-full rounded-lg bg-white px-4 py-3 font-medium text-black transition-colors hover:bg-gray-200 disabled:opacity-50"
                            >
                                {updating ? "Adding to Cart..." : "Add to Cart"}
                            </button>

                            {cartMessage && (
                                <p role="status" className="text-sm text-green-400">
                                    {cartMessage}
                                </p>
                            )}

                            {cartActionError && (
                                <p role="alert" className="text-sm text-red-400">
                                    {cartActionError}
                                </p>
                            )}

                            {cartError && (
                                <div className="space-y-2 text-sm text-amber-400">
                                    <p>{cartError}</p>
                                    <button
                                        type="button"
                                        disabled={updating}
                                        onClick={() => void refreshCart()}
                                        className="underline"
                                    >
                                        Refresh cart
                                    </button>
                                </div>
                            )}
                        </div>

                    </div>
                    </div>
                </div>
            )}
        </div>
    );
}

export default function InventoryItemPage() {
    return (
        <Suspense fallback={<p className="p-8">Loading inventory item...</p>}>
            <InventoryItemContent />
        </Suspense>
    );
}