import { useEffect } from "react";
import { injectStyles } from "@a2ui/react/styles";
import { AppShell } from "../components/layout/AppShell";
import { useChatStore } from "../stores/chatStore";

export default function App() {
  const loadThreads = useChatStore((state) => state.loadThreads);

  useEffect(() => {
    injectStyles();
    void loadThreads();
  }, [loadThreads]);

  return <AppShell />;
}
