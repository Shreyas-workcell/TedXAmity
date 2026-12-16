import "@/App.css";
import { CustomCursor } from '@/components/CustomCursor';
import { Navbar } from '@/components/Navbar';
import { Hero } from '@/components/Hero';
import { About } from '@/components/About';
import { Gallery } from '@/components/Gallery';
import { Events } from '@/components/Events';
import { Speakers } from '@/components/Speakers';
import { Registration } from '@/components/Registration';
import { Team } from '@/components/Team';
import { Sponsors } from '@/components/Sponsors';
import { Footer } from '@/components/Footer';
import { BrowserRouter, Routes, Route } from 'react-router-dom';
import AdminDashboard from '@/pages/AdminDashboard';
import Register from '@/pages/Register';
import RegisterForm from '@/pages/RegisterForm';
import Recruitment from '@/pages/Recruitment';
import { useCeremonyVisibility } from '@/hooks/useCeremonyVisibility';
import { Link } from 'react-router-dom';

const homepageSections = [
  ['about', About], ['gallery', Gallery], ['events', Events], ['speakers', Speakers],
  ['registration', Registration], ['team', Team], ['sponsors', Sponsors],
];

const HomePage = () => {
  const visible = useCeremonyVisibility() || {};
  return (
    <>
      <CustomCursor />
      <Navbar visible={visible} />
      <Hero showRegistration={visible.registration} showAbout={visible.about} />
      {homepageSections.map(([key, Section]) => visible[key] && <Section key={key} />)}
      <Footer visible={visible} />
    </>
  );
};

const CeremonyPage = ({ section, children }) => {
  const visibility = useCeremonyVisibility();
  if (visibility?.[section]) return children;
  return (
    <main className="grid min-h-screen place-content-center gap-4 px-6 text-center text-white">
      <h1 className="font-display text-2xl">{visibility ? 'This page is currently hidden' : 'Checking availability…'}</h1>
      <Link to="/" className="text-brand-red underline">Back to Home</Link>
    </main>
  );
};

function App() {
  return (
    <div className="App bg-black">
      <BrowserRouter>
        <Routes>
          <Route path="/" element={<HomePage />} />
          <Route path="/admin" element={<AdminDashboard />} />
          <Route path="/register" element={<CeremonyPage section="registration"><Register /></CeremonyPage>} />
          <Route path="/register/:eventId" element={<CeremonyPage section="registration"><RegisterForm /></CeremonyPage>} />
          <Route path="/recruitment" element={<CeremonyPage section="recruitment"><Recruitment /></CeremonyPage>} />
        </Routes>
      </BrowserRouter>
    </div>
  );
}

export default App;