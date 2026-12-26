import { useState, useEffect } from 'react';
import { useNavigate } from 'react-router-dom';
import axios from 'axios';
import { motion } from 'framer-motion';
import { Calendar, MapPin, ArrowRight, ArrowLeft } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { BACKEND_URL } from '@/lib/api';

const formatPrice = (value) => {
  if (value === null || value === undefined || value === '') return '₹499';
  const trimmed = String(value).trim();
  if (/^free$/i.test(trimmed)) return 'Free';
  if (/^\d+(\.\d+)?$/.test(trimmed)) return `₹${trimmed}`;
  return trimmed;
};

const isFacultyDemoEvent = (event) => {
  const id = String(event?.id || '').toLowerCase();
  const title = String(event?.title || '').toLowerCase();
  return (
    id === 'faculty-free-demo' ||
    id === 'faculty-queue-demo' ||
    title.includes('faculty demo') ||
    title.includes('queue demo')
  );
};

const Register = () => {
  const [activeEvents, setActiveEvents] = useState([]);
  const [loading, setLoading] = useState(true);
  const navigate = useNavigate();

  useEffect(() => {
    fetchActiveEvents();
  }, []);

  const fetchActiveEvents = async () => {
    try {
      const response = await axios.get(`${BACKEND_URL}/api/active-events`);
      const events = Array.isArray(response.data) ? response.data : [];
      setActiveEvents(events.filter((event) => !isFacultyDemoEvent(event)));
    } catch (error) {
      console.error('Error fetching events:', error);
    } finally {
      setLoading(false);
    }
  };

  const handleBackHome = () => {
    if (window.history.state && window.history.state.idx > 0) {
      navigate(-1);
    } else {
      navigate('/', { replace: true });
    }
  };

  const handleSelectEvent = (eventId) => {
    navigate(`/register/${eventId}`);
  };

  if (loading) {
    return (
      <div className="min-h-screen bg-black flex items-center justify-center">
        <p className="text-white/60 font-sans">Loading events...</p>
      </div>
    );
  }

  return (
    <div className="min-h-screen bg-black py-14 sm:py-20 px-4 sm:px-6 relative overflow-hidden">
      <div className="pointer-events-none absolute inset-0 bg-[radial-gradient(ellipse_at_top,_rgba(230,43,30,0.14),_transparent_55%)]" />

      <div className="max-w-6xl mx-auto relative z-10">
        <Button
          onClick={handleBackHome}
          variant="outline"
          className="mb-8 border-white/15 bg-black/60 text-white/80 hover:text-white hover:bg-white/10"
        >
          <ArrowLeft className="w-4 h-4 mr-2" />
          Back to Home
        </Button>

        <motion.div
          initial={{ opacity: 0, y: 24 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.5 }}
          className="text-center mb-14"
        >
          <p className="text-xs font-sans font-bold uppercase tracking-[0.28em] text-brand-red mb-4">
            TEDx Amity University Bengaluru
          </p>
          <h1 className="font-display text-4xl sm:text-5xl lg:text-7xl font-bold text-white mb-5 tracking-tight">
            <span className="text-brand-red">Register</span> for an Event
          </h1>
          <p className="text-white/70 font-sans text-base sm:text-lg max-w-2xl mx-auto">
            Select an upcoming event to choose your participant pass and continue registration.
          </p>
        </motion.div>

        {activeEvents.length === 0 ? (
          <motion.div
            initial={{ opacity: 0, scale: 0.96 }}
            animate={{ opacity: 1, scale: 1 }}
            transition={{ duration: 0.5 }}
            className="bg-[#0A0A0A] border border-white/10 rounded-2xl p-12 text-center"
          >
            <p className="text-white/70 font-sans text-xl mb-3">No active events at the moment</p>
            <p className="text-white/45 font-sans text-sm">Check back soon for upcoming events!</p>
          </motion.div>
        ) : (
          <div className={`grid gap-8 ${activeEvents.length === 1 ? 'max-w-2xl mx-auto' : 'md:grid-cols-2'}`}>
            {activeEvents.map((event, index) => {
              const isSoldOut = (event.confirmed_seats ?? event.seats_filled) >= event.total_seats;
              const isQueueOnly = (event.occupied_seats ?? event.seats_filled) >= event.total_seats;
              const amityFee = formatPrice(event.is_paid ? (event.amity_fee_amount ?? event.fee_amount) : 'Free');
              const externalFee = formatPrice(event.is_paid ? (event.external_fee_amount ?? event.fee_amount) : 'Free');

              return (
                <motion.div
                  key={event.id}
                  initial={{ opacity: 0, y: 32 }}
                  animate={{ opacity: 1, y: 0 }}
                  transition={{ duration: 0.5, delay: index * 0.08 }}
                  className="bg-[#0A0A0A] border border-white/10 rounded-2xl p-7 sm:p-9 hover:border-brand-red/50 transition-all duration-300 group flex flex-col justify-between"
                >
                  <div>
                    <p className="text-xs font-sans font-bold uppercase tracking-[0.22em] text-brand-red mb-2">
                      {event.title}
                    </p>
                    <h2 className="font-display text-3xl sm:text-4xl font-bold text-white mb-5">
                      {event.theme}
                    </h2>

                    <div className="space-y-3 mb-6">
                      <div className="flex items-center text-white/70">
                        <Calendar className="w-4 h-4 mr-3 text-brand-red shrink-0" />
                        <span className="font-sans text-sm">{event.event_date}</span>
                      </div>
                      <div className="flex items-center text-white/70">
                        <MapPin className="w-4 h-4 mr-3 text-brand-red shrink-0" />
                        <span className="font-sans text-sm">{event.venue}</span>
                      </div>
                    </div>

                    <p className="text-white/65 font-sans text-sm leading-relaxed mb-6">
                      {event.description}
                    </p>

                    {event.is_paid && (
                      <div className="grid grid-cols-2 gap-3 mb-7 rounded-xl border border-white/10 bg-black/70 p-4">
                        <div>
                          <p className="text-[11px] font-sans uppercase tracking-wider text-white/45">
                            Amity Student
                          </p>
                          <p className="font-display text-xl font-bold text-white mt-0.5">
                            {amityFee}
                          </p>
                        </div>
                        <div className="border-l border-white/10 pl-4">
                          <p className="text-[11px] font-sans uppercase tracking-wider text-white/45">
                            Non-Amity Student
                          </p>
                          <p className="font-display text-xl font-bold text-white mt-0.5">
                            {externalFee}
                          </p>
                        </div>
                      </div>
                    )}
                  </div>

                  {isSoldOut ? (
                    <div className="bg-red-500/15 border border-red-500/40 rounded-xl p-4 text-center">
                      <p className="text-red-400 font-bold font-sans">Event sold out</p>
                      <p className="text-red-400/70 text-xs mt-1 font-sans">All seats are confirmed</p>
                    </div>
                  ) : (
                    <Button
                      onClick={() => handleSelectEvent(event.id)}
                      className="w-full bg-brand-red hover:bg-brand-ember text-white font-bold py-6 text-base rounded-xl transition-all duration-200 group-hover:shadow-[0_0_25px_rgba(230,43,30,0.3)]"
                    >
                      {isQueueOnly ? 'Join the Queue' : 'Select Pass & Register'}
                      <ArrowRight className="w-5 h-5 ml-2" />
                    </Button>
                  )}
                </motion.div>
              );
            })}
          </div>
        )}
      </div>
    </div>
  );
};

export default Register;
