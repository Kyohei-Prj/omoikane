import { create } from "zustand";
import { persist } from "zustand/middleware";

interface LayoutState {
  sidebarOpen: boolean;
  artifactOpen: boolean;
  toggleSidebar: () => void;
  setArtifactOpen: (open: boolean) => void;
}

export const useLayoutStore = create<LayoutState>()(
  persist(
    (set) => ({
      sidebarOpen: true,
      artifactOpen: false,
      toggleSidebar: () => set((state) => ({ sidebarOpen: !state.sidebarOpen })),
      setArtifactOpen: (artifactOpen) => set({ artifactOpen }),
    }),
    { name: "chat-layout" },
  ),
);
