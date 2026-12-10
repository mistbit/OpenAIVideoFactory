import { useStudio } from "../../context/StudioContext";
import { Modal } from "../ui/Primitives";

export function LightboxModal() {
  const { lightbox, setLightbox } = useStudio();
  if (!lightbox) return null;

  return (
    <Modal
      open={Boolean(lightbox)}
      onClose={() => setLightbox(null)}
      title={lightbox.title || "大图预览"}
      maxWidth="max-w-[92vw]"
    >
      <div className="flex max-h-[82vh] items-center justify-center bg-black/5 p-3 dark:bg-black/30">
        <img
          src={lightbox.url}
          alt={lightbox.title || "预览大图"}
          className="max-h-[76vh] max-w-full rounded-lg object-contain shadow-lg"
        />
      </div>
    </Modal>
  );
}
