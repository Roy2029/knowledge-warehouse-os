import { useState } from "react";
import { Link, Outlet, useLocation } from "react-router-dom";
import SettingsModal from "./SettingsModal";

const navItems = [
  { path: "/inbox", label: "Inbox" },
  { path: "/collections", label: "Collections" },
  { path: "/topics", label: "Topics" },
  { path: "/processing", label: "Processing" },
  { path: "/study", label: "Study" },
  { path: "/wiki", label: "Wiki" },
  { path: "/search", label: "Search" },
  { path: "/library", label: "Library" },
  { path: "/help", label: "Help" },
];

export default function AppLayout() {
  const location = useLocation();
  const [showSettings, setShowSettings] = useState(false);

  return (
    <div className="flex h-screen">
      <aside className="w-56 bg-gray-900 text-white flex flex-col shrink-0">
        <div className="px-6 py-4 text-lg font-bold tracking-tight border-b border-gray-700">
          Research OS
        </div>
        <nav className="flex-1 py-4">
          {navItems.map((item) => {
            const active = location.pathname.startsWith(item.path);
            return (
              <Link
                key={item.path}
                to={item.path}
                className={`block px-6 py-2 text-sm transition-colors ${
                  active
                    ? "bg-gray-700 text-white font-medium"
                    : "text-gray-300 hover:bg-gray-800 hover:text-white"
                }`}
              >
                {item.label}
              </Link>
            );
          })}
        </nav>
        <div className="px-4 py-3 border-t border-gray-700">
          <button
            onClick={() => setShowSettings(true)}
            className="w-full px-3 py-2 text-sm text-gray-400 hover:text-white hover:bg-gray-800 rounded transition-colors text-left"
          >
            ⚙ 设置
          </button>
        </div>
      </aside>
      <main className="flex-1 overflow-auto">
        <div className="max-w-6xl mx-auto px-6 py-8">
          <Outlet />
        </div>
      </main>

      <SettingsModal
        open={showSettings}
        onClose={() => setShowSettings(false)}
      />
    </div>
  );
}
