import { Routes, Route, Navigate } from "react-router-dom";
import AppLayout from "./components/AppLayout";
import InboxPage from "./pages/InboxPage";
import ProcessingPage from "./pages/ProcessingPage";
import SearchPage from "./pages/SearchPage";
import SourceDetailPage from "./pages/SourceDetailPage";
import CollectionsPage from "./pages/CollectionsPage";
import TopicsPage from "./pages/TopicsPage";
import LibraryPage from "./pages/LibraryPage";
import DocumentPage from "./pages/DocumentPage";
import StudySessionListPage from "./pages/StudySessionListPage";
import StudySessionDetailPage from "./pages/StudySessionDetailPage";
import WikiListPage from "./pages/WikiListPage";
import WikiDetailPage from "./pages/WikiDetailPage";
import CollectionDetailPage from "./pages/CollectionDetailPage";
import HelpPage from "./pages/HelpPage";

export default function App() {
  return (
    <Routes>
      <Route element={<AppLayout />}>
        <Route path="/" element={<Navigate to="/inbox" replace />} />
        <Route path="/inbox" element={<InboxPage />} />
        <Route path="/collections" element={<CollectionsPage />} />
        <Route path="/collections/:id" element={<CollectionDetailPage />} />
        <Route path="/topics" element={<TopicsPage />} />
        <Route path="/processing" element={<ProcessingPage />} />
        <Route path="/sources/:id" element={<SourceDetailPage />} />
        <Route path="/library" element={<LibraryPage />} />
        <Route path="/search" element={<SearchPage />} />
        <Route path="/documents/:id" element={<DocumentPage />} />
        <Route path="/study" element={<StudySessionListPage />} />
        <Route path="/study/:id" element={<StudySessionDetailPage />} />
        <Route path="/wiki" element={<WikiListPage />} />
        <Route path="/wiki/:id" element={<WikiDetailPage />} />
        <Route path="/help" element={<HelpPage />} />
      </Route>
    </Routes>
  );
}
