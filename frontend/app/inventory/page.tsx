"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { useAuth } from "../../context/AuthContext";

import InventoryPhoto from "../../components/InventoryPhoto";

import Link from "next/link";

type InventoryCategory = {
  id: string;
  name: string;
};

type InventoryCategoryOption = InventoryCategory & {
  item_count: number;
};

type InventoryCategoriesResponse = {
  total: number;
  categories: InventoryCategoryOption[];
};

type InventoryItem = {
  id: string;
  name: string;
  colors: string | null;
  size: string | null;
  quantity: number | null;
  preview_photo_id: string | null;
  categories: InventoryCategory[];
};

type InventoryResponse = {
  total: number;
  limit: number;
  offset: number;
  items: InventoryItem[];
};

const ITEMS_PER_PAGE = 24;

export default function InventoryPage() {
  const { user, loading: authLoading } = useAuth();
  const router = useRouter();

  const [items, setItems] = useState<InventoryItem[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const [search, setSearch] = useState("");
  const [debouncedSearch, setDebouncedSearch] = useState("");

  // Category filtering
  const [categories, setCategories] = useState<InventoryCategoryOption[]>([]);
  const [selectedCategoryId, setSelectedCategoryId] = useState("");
  const [categoriesLoading, setCategoriesLoading] = useState(true);
  const [categoriesError, setCategoriesError] = useState("");

  // Inventory pagination
  const [currentPage, setCurrentPage] = useState(1);

    // Verify authentication
    useEffect(() => {
        if (authLoading) return;

        if (!user) {
        router.replace("/login");
        } else if (user.must_change_password) {
        router.replace("/change-password");
        }
    }, [authLoading, user, router]);

    // Debounce inventory search and reset pagination
    useEffect(() => {
        const timeout = setTimeout(() => {
            if (search.trim() !== debouncedSearch) {
                setDebouncedSearch(search.trim());
                setCurrentPage(1);
            }
        }, 350);

        return () => {
            clearTimeout(timeout);
        };
    }, [search, debouncedSearch]);

// Retrieve inventory categories
useEffect(() => {
  if (authLoading || !user || user.must_change_password) {
    return;
  }

  let cancelled = false;

  async function loadCategories() {
    try {
      setCategoriesLoading(true);
      setCategoriesError("");

      const response = await fetch(
        "http://localhost:8000/inventory/categories",
        { credentials: "include" }
      );

      if (!response.ok) {
        throw new Error(`Server returned ${response.status}`);
      }

      const data: InventoryCategoriesResponse = await response.json();

      if (!cancelled) {
        setCategories(data.categories);
      }
    } catch (err) {
      if (!cancelled) {
        setCategoriesError(
          err instanceof Error
            ? err.message
            : "Failed to load inventory categories."
        );
      }
    } finally {
      if (!cancelled) {
        setCategoriesLoading(false);
      }
    }
  }

  void loadCategories();

  return () => {
    cancelled = true;
  };
}, [authLoading, user]);

    // Retrieve inventory items
    useEffect(() => {
        if (authLoading || !user || user.must_change_password) {
        return;
        }

        let cancelled = false;

        async function loadInventory() {
        try {
            setLoading(true);
            setError("");

            const offset = (currentPage - 1) * ITEMS_PER_PAGE;

            const params = new URLSearchParams({
                limit: String(ITEMS_PER_PAGE),
                offset: String(offset),
            });

            if (debouncedSearch) {
                params.set("search", debouncedSearch);
            }

            if (selectedCategoryId) {
                params.set("category_id", selectedCategoryId);
            }

            const response = await fetch(
            `http://localhost:8000/inventory?${params.toString()}`,
            { credentials: "include" }
            );

            if (!response.ok) {
            throw new Error(`Server returned ${response.status}`);
            }

            const data: InventoryResponse = await response.json();

            if (!cancelled) {
            setItems(data.items);
            setTotal(data.total);
            }
        } catch (err) {
            if (!cancelled) {
            setError(
                err instanceof Error
                ? err.message
                : "Failed to load inventory."
            );
            }
        } finally {
            if (!cancelled) {
            setLoading(false);
            }
        }
        }

        void loadInventory();

        return () => {
        cancelled = true;
        };
    }, [authLoading, user, debouncedSearch, selectedCategoryId, currentPage]);

    // Pagination calculations
    const totalPages = Math.ceil(total / ITEMS_PER_PAGE);

    const startItem =
        items.length === 0
            ? 0
            : (currentPage - 1) * ITEMS_PER_PAGE + 1;

    const endItem =
        items.length === 0
            ? 0
            : Math.min(startItem + items.length - 1, total);

  if (authLoading || !user || user.must_change_password) {
    return <p className="p-8">Checking access...</p>;
  }

  return (
    <div className="mx-auto w-full max-w-7xl px-6 py-10">
      <h1 className="text-3xl font-semibold">
        Inventory
      </h1>

      <p className="mt-2 text-gray-400">
        Browse and search company inventory.
      </p>

    {/* Inventory search and category filtering */}
    <div className="mt-6 flex flex-col gap-3 sm:flex-row sm:items-center">

    {/* Search input */}
    <input
        type="search"
        aria-label="Search inventory"
        placeholder="Search inventory..."
        value={search}
        maxLength={200}
        onChange={(event) => setSearch(event.target.value)}
        className="w-full max-w-md rounded-lg border border-gray-800 bg-zinc-900 px-4 py-3 text-sm text-white outline-none transition-colors placeholder:text-gray-500 focus:border-blue-500"
    />

    {/* Category dropdown */}
    <select
        aria-label="Filter by category"
        value={selectedCategoryId}
        onChange={(event) => {
            setSelectedCategoryId(event.target.value);
            setCurrentPage(1);
        }}
        disabled={categoriesLoading || !!categoriesError}
        className="w-full rounded-lg border border-gray-800 bg-zinc-900 px-4 py-3 text-sm text-white outline-none transition-colors focus:border-blue-500 disabled:opacity-50 sm:w-auto"
    >
        <option value="">
        {categoriesLoading ? "Loading categories..." : "All categories"}
        </option>

        {categories.map((category) => (
        <option key={category.id} value={category.id}>
            {category.name} ({category.item_count})
        </option>
        ))}
    </select>

    </div>

    {/* Category retrieval error */}
    {categoriesError && (
    <p role="alert" className="mt-2 text-sm text-red-400">
        Unable to load categories: {categoriesError}
    </p>
    )}

        {loading && (
            <p className="mt-8">Loading inventory...</p>
        )}

        {error && (
            <p role="alert" className="mt-8 text-red-400">
            {error}
            </p>
        )}

        {!loading && !error && (
            <div className="mt-8">
            <p className="text-sm text-gray-400">
                Showing {startItem}–{endItem} of {total} inventory items
            </p>

            {items.length === 0 && (
                <div className="mt-6 rounded-xl border border-gray-800 bg-zinc-950 px-6 py-12 text-center">
                    <h2 className="text-lg font-semibold text-white">
                        No inventory items found
                    </h2>

                    <p className="mt-2 text-sm text-gray-400">
                        Try adjusting your search or category filter.
                    </p>
                </div>
            )}

            <div className="mt-6 grid grid-cols-1 gap-6 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
            {items.map((item) => (
                <Link
                    key={item.id}
                    href={`/inventory/${item.id}`}
                    className="block cursor-pointer overflow-hidden rounded-xl border border-gray-800 bg-zinc-950 transition-colors hover:border-gray-500"
                >
                {/* Inventory photograph */}
                <InventoryPhoto
                key={item.preview_photo_id ?? "no-photo"}
                photoId={item.preview_photo_id}
                itemName={item.name}
                />

                {/* Inventory information */}
                <div className="space-y-3 p-4">
                    <h2 className="font-semibold text-white">
                    {item.name}
                    </h2>

                    {/* Categories */}
                    <div className="flex flex-wrap gap-1">
                    {item.categories.length > 0 ? (
                        item.categories.map((category) => (
                        <span
                            key={category.id}
                            className="rounded-md bg-zinc-800 px-2 py-1 text-xs text-gray-300"
                        >
                            {category.name}
                        </span>
                        ))
                    ) : (
                        <span className="text-xs text-gray-500">
                        Uncategorized
                        </span>
                    )}
                    </div>

                    {/* Item attributes */}
                    <div className="space-y-1 border-t border-gray-800 pt-3 text-sm text-gray-400">
                    <p>Color: {item.colors ?? "Unknown"}</p>
                    <p>Size: {item.size ?? "Unknown"}</p>
                    <p>Quantity: {item.quantity ?? "Unknown"}</p>
                    </div>
                </div>
                </Link>
            ))}
            </div>

            {/* Inventory pagination */}
            {totalPages > 1 && (
                <div className="mt-8 flex items-center justify-between border-t border-gray-800 pt-6">

                    <button
                        type="button"
                        disabled={currentPage <= 1}
                        onClick={() => {
                            setCurrentPage((previous) => previous - 1);
                            window.scrollTo({ top: 0, behavior: "smooth" });
                        }}
                        className="rounded-lg border border-gray-800 px-4 py-2 text-sm transition-colors hover:bg-zinc-800 disabled:cursor-not-allowed disabled:opacity-40"
                    >
                        Previous
                    </button>

                    <p className="text-sm text-gray-400">
                        Page {currentPage} of {totalPages}
                    </p>

                    <button
                        type="button"
                        disabled={currentPage >= totalPages}
                        onClick={() => {
                            setCurrentPage((previous) => previous + 1);
                            window.scrollTo({ top: 0, behavior: "smooth" });
                        }}
                        className="rounded-lg border border-gray-800 px-4 py-2 text-sm transition-colors hover:bg-zinc-800 disabled:cursor-not-allowed disabled:opacity-40"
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