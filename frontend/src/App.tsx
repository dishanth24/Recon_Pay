import { Link, Route, Routes } from "react-router-dom";
import { ActivityFeed } from "./components/ActivityFeed";
import { AppUIProvider } from "./components/AppUIContext";
import { CommandPalette } from "./components/CommandPalette";
import { DemoModeBar } from "./components/DemoModeBar";
import { ToastProvider } from "./components/Toast";
import { TryToCheatModal } from "./components/TryToCheatModal";
import ControlPage from "./pages/ControlPage";
import LandingPage from "./pages/LandingPage";
import LiveDetectionPage from "./pages/LiveDetectionPage";
import MePage from "./pages/MePage";
import ShopPage from "./pages/ShopPage";
import WarRoomPage from "./pages/WarRoomPage";
import WelcomePage from "./pages/WelcomePage";

function NotFoundPage() {
  return (
    <main className="bg-grid-warm mx-auto flex min-h-screen flex-col items-center justify-center px-6 py-12 text-center">
      <h1 className="font-display text-3xl font-black text-[#1A1A1C]">Not found</h1>
      <Link
        to="/"
        className="mt-6 rounded-full bg-[#1A1A1C] px-6 py-3 text-sm font-bold text-white hover:bg-[#FF4F17]"
      >
        Home
      </Link>
    </main>
  );
}

export default function App() {
  return (
    <AppUIProvider>
      <ToastProvider>
        <Routes>
          <Route path="/" element={<LandingPage />} />
          <Route path="/welcome" element={<WelcomePage />} />
          <Route path="/shop" element={<ShopPage />} />
          <Route path="/live" element={<LiveDetectionPage />} />
          <Route path="/control" element={<ControlPage />} />
          <Route path="/incident" element={<WarRoomPage />} />
          <Route path="/me/:token" element={<MePage />} />
          <Route path="*" element={<NotFoundPage />} />
        </Routes>
        <CommandPalette />
        <ActivityFeed />
        <DemoModeBar />
        <TryToCheatModal />
      </ToastProvider>
    </AppUIProvider>
  );
}
