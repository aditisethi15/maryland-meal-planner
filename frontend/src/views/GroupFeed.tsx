import { useEffect, useRef, useState } from "react";
import { api } from "../api";
import type { GroupMeal, GroupMember } from "../types";

const MAX_SIDE = 1280;
const JPEG_QUALITY = 0.82;

/**
 * Shrinks a photo in the browser and re-encodes it as JPEG. Phone photos are often 5-10 MB;
 * this keeps uploads small, and re-encoding drops EXIF metadata such as GPS location.
 */
export async function resizeImage(file: File): Promise<string> {
  const url = URL.createObjectURL(file);
  try {
    const img = await new Promise<HTMLImageElement>((resolve, reject) => {
      const el = new Image();
      el.onload = () => resolve(el);
      el.onerror = () => reject(new Error("This browser can't read that image. Try a JPEG or PNG."));
      el.src = url;
    });
    const scale = Math.min(1, MAX_SIDE / Math.max(img.naturalWidth, img.naturalHeight));
    const canvas = document.createElement("canvas");
    canvas.width = Math.round(img.naturalWidth * scale);
    canvas.height = Math.round(img.naturalHeight * scale);
    canvas.getContext("2d")!.drawImage(img, 0, 0, canvas.width, canvas.height);
    return canvas.toDataURL("image/jpeg", JPEG_QUALITY);
  } finally {
    URL.revokeObjectURL(url);
  }
}

function RatingRow({ group, member, onSaved }: { group: GroupMeal; member: GroupMember; onSaved: () => void }) {
  const saved = group.ratings.find((r) => r.member_id === member.member_id);
  const [stars, setStars] = useState(saved?.stars ?? 0);
  const [comment, setComment] = useState(saved?.comment ?? "");
  const [state, setState] = useState<"idle" | "saving" | "saved" | "error">("idle");

  // Show what's saved when another group meal is opened (not after our own save, so "Saved" stays visible).
  useEffect(() => {
    setStars(saved?.stars ?? 0);
    setComment(saved?.comment ?? "");
    setState("idle");
  }, [group.group_id]);

  async function save(e: React.FormEvent) {
    e.preventDefault();
    if (!stars) return;
    setState("saving");
    try {
      await api.rateGroup(group.group_id, member.member_id, stars, comment);
      setState("saved");
      onSaved();
    } catch {
      setState("error");
    }
  }

  return (
    <form className="rating-row" onSubmit={save}>
      <strong className="rating-name">{member.name}</strong>
      <div className="stars" role="radiogroup" aria-label={`${member.name}'s rating`}>
        {[1, 2, 3, 4, 5].map((n) => (
          <button
            key={n}
            type="button"
            role="radio"
            aria-checked={stars === n}
            aria-label={`${n} star${n === 1 ? "" : "s"}`}
            className={`star ${n <= stars ? "on" : ""}`}
            onClick={() => {
              setStars(n);
              setState("idle");
            }}
          >
            ★
          </button>
        ))}
      </div>
      <input
        value={comment}
        onChange={(e) => {
          setComment(e.target.value);
          setState("idle");
        }}
        maxLength={300}
        placeholder="What did you think?"
        aria-label={`${member.name}'s comment`}
      />
      <button type="submit" className="secondary" disabled={!stars || state === "saving"}>
        {state === "saving" ? "Saving…" : "Save"}
      </button>
      {state === "saved" && <span className="ok-text">Saved</span>}
      {state === "error" && <span className="err">Couldn't save</span>}
    </form>
  );
}

export function GroupFeed({ group, onChange }: { group: GroupMeal; onChange: (g: GroupMeal) => void }) {
  const fileInput = useRef<HTMLInputElement>(null);
  const [caption, setCaption] = useState("");
  const [uploading, setUploading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const reload = async () => onChange(await api.group(group.group_id));

  async function upload(e: React.FormEvent) {
    e.preventDefault();
    const files = Array.from(fileInput.current?.files ?? []);
    if (files.length === 0) return;
    setUploading(true);
    setError(null);
    try {
      for (const file of files) {
        await api.addGroupPhoto(group.group_id, await resizeImage(file), caption);
      }
      setCaption("");
      if (fileInput.current) fileInput.current.value = "";
      await reload();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setUploading(false);
    }
  }

  async function removePhoto(photoId: number) {
    const photo = group.photos.find((p) => p.photo_id === photoId);
    if (!photo) return;
    try {
      await api.deleteGroupPhoto(photo);
      await reload();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  }

  return (
    <section className="group-feed" aria-label="Photos and ratings">
      <div className="feed-head">
        <h3>How was it?</h3>
        {group.average_rating != null && (
          <span className="rating-average" aria-label={`Average rating ${group.average_rating} out of 5`}>
            ★ {group.average_rating} <small>/ 5 from {group.ratings.length}</small>
          </span>
        )}
      </div>

      <form className="upload-row" onSubmit={upload}>
        <input ref={fileInput} type="file" accept="image/*" multiple aria-label="Photos of the meal" />
        <input
          value={caption}
          onChange={(e) => setCaption(e.target.value)}
          maxLength={200}
          placeholder="Caption (optional)"
          aria-label="Caption"
        />
        <button type="submit" className="secondary" disabled={uploading}>
          {uploading ? "Uploading…" : "Add photos"}
        </button>
      </form>
      {error && (
        <div className="error" role="alert">
          {error}
        </div>
      )}

      {group.photos.length > 0 ? (
        <div className="gallery">
          {group.photos.map((p) => (
            <figure key={p.photo_id}>
              <img src={p.url} alt={p.caption || `Photo from ${group.meal}`} loading="lazy" />
              <figcaption>
                <span>{p.caption}</span>
                <button type="button" className="link" onClick={() => removePhoto(p.photo_id)}>
                  Delete
                </button>
              </figcaption>
            </figure>
          ))}
        </div>
      ) : (
        <p className="muted">No photos yet. Snap your trays and add them here.</p>
      )}

      <div className="ratings">
        {group.members.map((m) => (
          <RatingRow key={m.member_id} group={group} member={m} onSaved={reload} />
        ))}
      </div>
    </section>
  );
}
