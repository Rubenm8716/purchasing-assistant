"use client";

import { useState } from "react";

type InventoryPhotoProps = {
  photoId: string | null;
  itemName: string;
};

export default function InventoryPhoto({
  photoId,
  itemName,
}: InventoryPhotoProps) {
  const [failed, setFailed] = useState(false);

  return (
    <div className="flex aspect-[4/3] items-center justify-center overflow-hidden bg-zinc-900">
      {photoId && !failed ? (
        <img
          src={`http://localhost:8000/inventory/photos/${photoId}/file`}
          alt={itemName}
          loading="lazy"
          className="h-full w-full object-contain"
          onError={() => setFailed(true)}
        />
      ) : (
        <p className="text-sm text-gray-500">
          {failed
            ? "Image unavailable"
            : "No image available"}
        </p>
      )}
    </div>
  );
}