import { useState, useEffect, useCallback, useMemo } from 'react';
import { useParams, useNavigate } from 'react-router-dom';
import axios from 'axios';
import { motion } from 'framer-motion';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { TicketCard } from '@/components/TicketCard';
import { PassIncludes } from '@/components/PassIncludes';
import { WaitingOverlay } from '@/components/WaitingOverlay';
import { getEventConfig } from '@/lib/eventConfig';
import { BACKEND_URL } from '@/lib/api';
import { useReservation } from '@/hooks/useReservation';
import { ReservationStatus } from '@/components/ReservationStatus';
import {
  ArrowLeft,
  ArrowRight,
  CheckCircle2,
  GraduationCap,
  Briefcase,
  Calendar,
  MapPin,
  AlertCircle,
  Loader2,
  ShieldCheck,
  IdCard,
} from 'lucide-react';

const EMAIL_REGEX = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
const AADHAAR_REGEX = /^\d{12}$/;

const formatFeeDisplay = (feeAmount, isPaid = true) => {
  if (!isPaid) return 'Free';
  const raw = feeAmount === null || feeAmount === undefined || String(feeAmount).trim() === ''
    ? '499'
    : String(feeAmount).trim();
  if (/^free$/i.test(raw)) return 'Free';
  if (/^\d+(\.\d+)?$/.test(raw)) return `₹${raw}`;
  return raw;
};

const RegisterForm = () => {
  const { eventId, category: routeCategory } = useParams();
  const navigate = useNavigate();
  const [event, setEvent] = useState(null);
  const [loading, setLoading] = useState(true);
  const flow = useReservation(eventId);
  const submitting = flow.busy === 'submitting';
  const registrationResult =
    flow.reservation?.state === 'CONFIRMED' ? flow.reservation.registration : null;

  const [submitError, setSubmitError] = useState('');
  const [fieldErrors, setFieldErrors] = useState({});
  const [showOverlayError, setShowOverlayError] = useState(false);

  const [formData, setFormData] = useState({
    name: '',
    email: '',
    contact_number: '',
    aadhaar_number: '',
    dob: '',
    enrollment_number: '',
    course: '',
    school: '',
    organization: '',
    selected_sessions: [],
  });

  // Normalize route category: undefined = category selection screen
  const normalizedCategory = useMemo(() => {
    if (!routeCategory) return null;
    const lowered = routeCategory.toLowerCase();
    if (lowered === 'amity' || lowered === 'external') return lowered;
    return 'invalid';
  }, [routeCategory]);

  // Redirect invalid category slugs cleanly without creating duplicate history entries
  useEffect(() => {
    if (normalizedCategory === 'invalid') {
      navigate(`/register/${eventId}`, { replace: true });
    }
  }, [normalizedCategory, eventId, navigate]);

  // Clear stale field errors when switching between category routes
  useEffect(() => {
    setFieldErrors({});
    setSubmitError('');
  }, [normalizedCategory]);

  const fetchEvent = useCallback(async () => {
    try {
      const response = await axios.get(`${BACKEND_URL}/api/active-events/${eventId}`);
      setEvent(response.data);
    } catch (error) {
      console.error('Error fetching event:', error);
    } finally {
      setLoading(false);
    }
  }, [eventId]);

  useEffect(() => {
    fetchEvent();
  }, [fetchEvent]);

  const hasInAppHistory = () => Boolean(window.history.state && window.history.state.idx > 0);

  const handleBackFromSelection = () => {
    if (hasInAppHistory()) {
      navigate(-1);
    } else {
      navigate('/', { replace: true });
    }
  };

  const handleBackFromForm = () => {
    if (hasInAppHistory()) {
      navigate(-1);
    } else {
      navigate(`/register/${eventId}`, { replace: true });
    }
  };

  const handleFieldChange = (field, value) => {
    setFormData((prev) => ({ ...prev, [field]: value }));
    if (fieldErrors[field]) {
      setFieldErrors((prev) => {
        const next = { ...prev };
        delete next[field];
        return next;
      });
    }
    if (submitError) {
      setSubmitError('');
    }
  };

  const handleAadhaarChange = (rawValue) => {
    const hasNonDigit = /\D/.test(rawValue);
    const digitsOnly = rawValue.replace(/\D/g, '').slice(0, 12);
    setFormData((prev) => ({ ...prev, aadhaar_number: digitsOnly }));

    if (hasNonDigit) {
      setFieldErrors((prev) => ({
        ...prev,
        aadhaar_number: 'Aadhaar number must contain digits only (no letters or symbols).',
      }));
    } else if (fieldErrors.aadhaar_number) {
      setFieldErrors((prev) => {
        const next = { ...prev };
        delete next.aadhaar_number;
        return next;
      });
    }
    if (submitError) setSubmitError('');
  };

  const validateForm = (category) => {
    const errors = {};
    if (!formData.name.trim()) {
      errors.name = 'Full name is required.';
    }
    if (!formData.email.trim() || !EMAIL_REGEX.test(formData.email.trim())) {
      errors.email = 'Please enter a valid email address.';
    }
    if (!formData.contact_number.trim() || formData.contact_number.replace(/\D/g, '').length < 7) {
      errors.contact_number = 'Please enter a valid mobile number.';
    }
    if (!formData.aadhaar_number.trim()) {
      errors.aadhaar_number = 'Aadhaar number is required.';
    } else if (!AADHAAR_REGEX.test(formData.aadhaar_number.trim())) {
      errors.aadhaar_number = 'Aadhaar number must be exactly 12 digits.';
    }
    if (category === 'amity') {
      if (!formData.enrollment_number.trim()) {
        errors.enrollment_number = 'Enrollment number is required.';
      }
      if (!formData.course.trim()) {
        errors.course = 'Course is required.';
      }
      if (!formData.school.trim()) {
        errors.school = 'School is required.';
      }
    } else {
      if (!formData.dob.trim()) {
        errors.dob = 'Date of birth is required.';
      }
      if (!formData.organization.trim()) {
        errors.organization = 'Institution or organization is required.';
      }
    }

    setFieldErrors(errors);
    return Object.keys(errors).length === 0;
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    if (submitting || !normalizedCategory || normalizedCategory === 'invalid') return;

    setSubmitError('');
    if (!validateForm(normalizedCategory)) {
      setSubmitError('Please fix the highlighted fields before continuing.');
      return;
    }

    // Payable amount is NEVER submitted from the frontend — it is computed on the backend.
    const payload = {
      event_id: eventId,
      participant_category: normalizedCategory,
      name: formData.name.trim(),
      email: formData.email.trim(),
      contact_number: formData.contact_number.trim(),
      aadhaar_number: formData.aadhaar_number.trim(),
      dob: formData.dob.trim(),
      selected_sessions: formData.selected_sessions,
    };

    if (normalizedCategory === 'amity') {
      payload.enrollment_number = formData.enrollment_number.trim();
      payload.course = formData.course.trim();
      payload.school = formData.school.trim();
    } else {
      payload.organization = formData.organization.trim();
    }

    setShowOverlayError(true);
    await flow.submit(payload);
  };

  if (loading || flow.recovering || normalizedCategory === 'invalid') {
    return (
      <div className="min-h-screen bg-black flex items-center justify-center">
        <div className="flex items-center gap-3 text-white/60 font-sans">
          <Loader2 className="w-5 h-5 animate-spin text-brand-red" />
          <span>Loading registration details...</span>
        </div>
      </div>
    );
  }

  if (!event) {
    return (
      <div className="min-h-screen bg-black flex items-center justify-center px-6">
        <div className="text-center bg-[#0A0A0A] border border-white/10 rounded-2xl p-10 max-w-md w-full space-y-5">
          <p className="text-white/75 font-sans text-lg">Event not found</p>
          <Button
            onClick={() => navigate('/', { replace: true })}
            variant="outline"
            className="border-white/20 text-white hover:bg-white/10"
          >
            Back to Home
          </Button>
        </div>
      </div>
    );
  }

  // Confirmed registration ticket view
  const eventConfig = getEventConfig(event);
  const fieldCfg = eventConfig.form.fields;
  const registrationClosedByConfig =
    !eventConfig.registration_open ||
    (eventConfig.registration_opens &&
      !Number.isNaN(Date.parse(eventConfig.registration_opens)) &&
      Date.now() < Date.parse(eventConfig.registration_opens));

  if (registrationResult) {
    return (
      <div className="min-h-screen bg-black py-16 px-4 sm:px-6">
        <div className="max-w-4xl mx-auto">
          <motion.div
            initial={{ opacity: 0, y: 20 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.45 }}
            className="bg-[#0A0A0A] border border-white/10 rounded-2xl p-6 sm:p-10 space-y-8"
          >
            <div className="text-center space-y-3">
              <div className="w-16 h-16 rounded-full bg-brand-red/15 border border-brand-red/40 flex items-center justify-center mx-auto">
                <CheckCircle2 className="w-9 h-9 text-brand-red" />
              </div>
              <p className="text-xs font-sans font-bold uppercase tracking-[0.25em] text-brand-red">
                Registration Confirmed
              </p>
              <h2 className="font-display text-3xl sm:text-4xl font-bold text-white">
                Welcome, {registrationResult.name}
              </h2>
              <p className="text-white/70 font-sans max-w-xl mx-auto text-sm sm:text-base">
                You are registered for{' '}
                <span className="text-white font-semibold">
                  {event.title} — {event.theme}
                </span>
                . {eventConfig.waiting_screen.success_message}
              </p>
            </div>

            {/* Key Summary Strip */}
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-4 bg-black/70 border border-white/10 rounded-xl p-4 sm:p-5 text-center sm:text-left">
              <div>
                <p className="text-white/45 text-xs font-sans uppercase tracking-wider">
                  Unique Registration ID
                </p>
                <p className="text-brand-red font-mono font-bold text-lg mt-1">
                  {registrationResult.uid}
                </p>
              </div>
              <div>
                <p className="text-white/45 text-xs font-sans uppercase tracking-wider">
                  Event
                </p>
                <p className="text-white font-sans font-semibold mt-1 truncate">
                  {event.title} ({event.theme})
                </p>
              </div>
              <div>
                <p className="text-white/45 text-xs font-sans uppercase tracking-wider">
                  Participant Category
                </p>
                <p className="text-white font-sans font-semibold mt-1">
                  {registrationResult.participant_category === 'external'
                    ? 'Non-Amity Student'
                    : 'Amity Student'}
                </p>
              </div>
            </div>

            {/* Downloadable Two-Tone QR Ticket */}
            <TicketCard registration={registrationResult} event={event} />

            {/* Event-day verification reminder */}
            <div className="rounded-xl border border-white/10 bg-black/60 p-4 flex items-start gap-3 text-sm font-sans text-white/75">
              <IdCard className="w-5 h-5 text-brand-red shrink-0 mt-0.5" />
              <p>
                <span className="text-white font-semibold">Event-Day Verification:</span>{' '}
                Please bring your original, unmasked Aadhaar card
                {registrationResult.participant_category !== 'external'
                  ? ' and your Amity University college ID card'
                  : ''}{' '}
                for entry verification.
              </p>
            </div>

            <div className="pt-2 flex justify-center">
              <Button
                onClick={() => navigate('/', { replace: true })}
                variant="outline"
                className="border-white/20 text-white/80 hover:text-white hover:bg-white/10"
              >
                Back to Home
              </Button>
            </div>
          </motion.div>
        </div>
      </div>
    );
  }

  // Immediate animated waiting overlay while submitting (or displaying retryable submit error)
  if (submitting) {
    return (
      <WaitingOverlay
        show
        message={eventConfig.waiting_screen.message}
        theme={eventConfig.waiting_screen.theme}
      />
    );
  }

  // Active reservation / Stripe return status view
  if (flow.reservation || flow.session?.id) {
    return (
      <ReservationStatus
        flow={flow}
        event={event}
        onBack={handleBackFromSelection}
      />
    );
  }

  // Registration closed via Admin Event Config
  if (registrationClosedByConfig) {
    return (
      <div className="min-h-screen bg-black flex items-center justify-center px-6">
        <div className="bg-[#0A0A0A] border border-white/15 rounded-2xl p-8 max-w-lg text-white space-y-4 text-center">
          <h1 className="font-display text-3xl font-bold">Registration Closed</h1>
          <p className="text-white/70 font-sans">
            Registration for {event.title} is currently closed. Please check back later for updates.
          </p>
          <Button
            onClick={handleBackFromSelection}
            className="bg-brand-red hover:bg-brand-ember text-white"
          >
            Back to Events
          </Button>
        </div>
      </div>
    );
  }

  // Sold out state (underlying backend capacity check preserved; no numeric seat counters displayed)
  if ((event.confirmed_seats ?? event.seats_filled) >= event.total_seats) {
    return (
      <div className="min-h-screen bg-black flex items-center justify-center px-6">
        <div className="bg-[#0A0A0A] border border-white/15 rounded-2xl p-8 max-w-lg text-white space-y-4 text-center">
          <h1 className="font-display text-3xl font-bold">Registration Closed</h1>
          <p className="text-white/70 font-sans">
            This event is currently at full capacity for {event.title}. Please check back for future events.
          </p>
          <Button
            onClick={handleBackFromSelection}
            className="bg-brand-red hover:bg-brand-ember text-white"
          >
            Back to Events
          </Button>
        </div>
      </div>
    );
  }

  const amityFeeDisplay = formatFeeDisplay(
    event.amity_fee_amount ?? event.fee_amount,
    event.is_paid
  );
  const externalFeeDisplay = formatFeeDisplay(
    event.external_fee_amount ?? event.fee_amount,
    event.is_paid
  );

  // STEP 1: Participant Category Selection Screen (/register/:eventId)
  if (!normalizedCategory) {
    return (
      <div className="min-h-screen bg-black py-12 sm:py-18 px-4 sm:px-6 relative overflow-hidden">
        <div className="pointer-events-none absolute inset-0 bg-[radial-gradient(ellipse_at_top,_rgba(230,43,30,0.16),_transparent_55%)]" />

        <div className="max-w-5xl mx-auto relative z-10 space-y-10">
          <Button
            onClick={handleBackFromSelection}
            variant="outline"
            className="border-white/15 bg-black/60 text-white/80 hover:text-white hover:bg-white/10"
          >
            <ArrowLeft className="w-4 h-4 mr-2" />
            Back
          </Button>

          {/* Header */}
          <motion.div
            initial={{ opacity: 0, y: 20 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.45 }}
            className="text-center space-y-4"
          >
            <p className="text-xs font-sans font-bold uppercase tracking-[0.28em] text-brand-red">
              {event.title}
            </p>
            <h1 className="font-display text-4xl sm:text-5xl lg:text-6xl font-bold text-white tracking-tight">
              Choose Your <span className="text-brand-red">Participant Pass</span>
            </h1>
            <p className="text-white/65 font-sans text-base sm:text-lg max-w-2xl mx-auto">
              Are you currently a student at Amity University Bengaluru? Select your category below to proceed with your registration.
            </p>
            <div className="flex flex-wrap items-center justify-center gap-x-6 gap-y-2 pt-2 text-sm text-white/65 font-sans">
              <span className="inline-flex items-center gap-2">
                <Calendar className="w-4 h-4 text-brand-red" />
                {event.event_date}
              </span>
              <span className="inline-flex items-center gap-2">
                <MapPin className="w-4 h-4 text-brand-red" />
                {event.venue}
              </span>
            </div>
          </motion.div>

          {/* Two Category Selection Cards */}
          <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
            {/* Option 1: Amity Student */}
            <motion.button
              type="button"
              initial={{ opacity: 0, y: 20 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.45, delay: 0.05 }}
              whileHover={{ y: -4 }}
              onClick={() => navigate(`/register/${eventId}/amity`)}
              className="group text-left rounded-2xl border border-white/15 bg-[#0A0A0A] p-7 sm:p-8 flex flex-col justify-between transition-all duration-200 hover:border-brand-red hover:shadow-[0_0_32px_rgba(230,43,30,0.18)]"
            >
              <div>
                <div className="flex items-start justify-between gap-4 mb-6">
                  <div className="w-14 h-14 rounded-xl bg-brand-red/15 border border-brand-red/35 flex items-center justify-center text-brand-red transition-colors duration-200 group-hover:bg-brand-red group-hover:text-white">
                    <GraduationCap className="w-7 h-7" />
                  </div>
                  <div className="text-right">
                    <p className="text-[11px] font-sans font-semibold uppercase tracking-wider text-white/45">
                      Individual Pass
                    </p>
                    <p className="font-display text-3xl sm:text-4xl font-bold text-white">
                      {amityFeeDisplay}
                    </p>
                  </div>
                </div>

                <h2 className="font-display text-2xl sm:text-3xl font-bold text-white mb-2">
                  Yes, I am an Amity Student
                </h2>
                <p className="font-sans text-sm text-white/60 leading-relaxed mb-6">
                  For currently enrolled students of Amity University. Register with your enrollment details and Aadhaar number.
                </p>

                <ul className="space-y-2.5 text-xs sm:text-sm font-sans text-white/75 mb-8">
                  <li className="flex items-center gap-2.5">
                    <ShieldCheck className="w-4 h-4 text-brand-red shrink-0" />
                    No Aadhaar or college ID card upload required
                  </li>
                  <li className="flex items-center gap-2.5">
                    <IdCard className="w-4 h-4 text-brand-red shrink-0" />
                    Bring original unmasked Aadhaar &amp; college ID on event day
                  </li>
                </ul>
              </div>

              <div className="inline-flex items-center justify-between w-full rounded-xl bg-brand-red px-5 py-3.5 font-sans font-bold text-sm sm:text-base text-white transition-colors duration-200 group-hover:bg-brand-ember">
                <span>Continue as Amity Student</span>
                <ArrowRight className="w-5 h-5 transition-transform duration-200 group-hover:translate-x-1" />
              </div>
            </motion.button>

            {/* Option 2: Non-Amity Student */}
            <motion.button
              type="button"
              initial={{ opacity: 0, y: 20 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.45, delay: 0.12 }}
              whileHover={{ y: -4 }}
              onClick={() => navigate(`/register/${eventId}/external`)}
              className="group text-left rounded-2xl border border-white/15 bg-[#0A0A0A] p-7 sm:p-8 flex flex-col justify-between transition-all duration-200 hover:border-brand-red hover:shadow-[0_0_32px_rgba(230,43,30,0.18)]"
            >
              <div>
                <div className="flex items-start justify-between gap-4 mb-6">
                  <div className="w-14 h-14 rounded-xl bg-white/10 border border-white/20 flex items-center justify-center text-white transition-colors duration-200 group-hover:bg-brand-red group-hover:border-brand-red">
                    <Briefcase className="w-7 h-7" />
                  </div>
                  <div className="text-right">
                    <p className="text-[11px] font-sans font-semibold uppercase tracking-wider text-white/45">
                      Individual Pass
                    </p>
                    <p className="font-display text-3xl sm:text-4xl font-bold text-white">
                      {externalFeeDisplay}
                    </p>
                  </div>
                </div>

                <h2 className="font-display text-2xl sm:text-3xl font-bold text-white mb-2">
                  No, I am a Non-Amity Student
                </h2>
                <p className="font-sans text-sm text-white/60 leading-relaxed mb-6">
                  For students from other institutions, guests, and working professionals attending TEDx Amity Bengaluru.
                </p>

                <ul className="space-y-2.5 text-xs sm:text-sm font-sans text-white/75 mb-8">
                  <li className="flex items-center gap-2.5">
                    <ShieldCheck className="w-4 h-4 text-brand-red shrink-0" />
                    No Aadhaar card image upload required
                  </li>
                  <li className="flex items-center gap-2.5">
                    <IdCard className="w-4 h-4 text-brand-red shrink-0" />
                    Bring original unmasked Aadhaar card on event day
                  </li>
                </ul>
              </div>

              <div className="inline-flex items-center justify-between w-full rounded-xl border border-white/20 bg-white/10 px-5 py-3.5 font-sans font-bold text-sm sm:text-base text-white transition-colors duration-200 group-hover:bg-brand-red group-hover:border-brand-red">
                <span>Continue as Non-Amity Student</span>
                <ArrowRight className="w-5 h-5 transition-transform duration-200 group-hover:translate-x-1" />
              </div>
            </motion.button>
          </div>

          {/* What Your Pass Includes */}
          <PassIncludes benefits={eventConfig.benefits} />
        </div>
      </div>
    );
  }

  // Category disabled via Admin Event Config
  if (!eventConfig.categories[normalizedCategory]?.enabled) {
    return (
      <div className="min-h-screen bg-black flex items-center justify-center px-6">
        <div className="bg-[#0A0A0A] border border-white/15 rounded-2xl p-8 max-w-lg text-white space-y-4 text-center">
          <h1 className="font-display text-3xl font-bold">Category Unavailable</h1>
          <p className="text-white/70 font-sans">
            {normalizedCategory === 'amity' ? 'Amity Student' : 'Non-Amity Student'} registration is currently closed for {event.title}.
          </p>
          <Button
            onClick={handleBackFromForm}
            className="bg-brand-red hover:bg-brand-ember text-white"
          >
            Choose Another Category
          </Button>
        </div>
      </div>
    );
  }

  // STEP 2: Dedicated Registration Form (/register/:eventId/amity or /register/:eventId/external)
  const isAmity = normalizedCategory === 'amity';
  const showAmityDob = isAmity ? fieldCfg.dob_amity.enabled : true;
  const activeFeeDisplay = isAmity ? amityFeeDisplay : externalFeeDisplay;
  const inputBaseClass =
    'bg-black/80 border-white/15 text-white placeholder:text-white/30 focus:border-brand-red focus-visible:ring-brand-red/30 h-11 rounded-lg transition-colors';

  return (
    <div className="min-h-screen bg-black py-12 sm:py-16 px-4 sm:px-6 relative overflow-hidden">
      <div className="pointer-events-none absolute inset-0 bg-[radial-gradient(ellipse_at_top,_rgba(230,43,30,0.14),_transparent_55%)]" />

      <div className="max-w-4xl mx-auto relative z-10 space-y-8">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <Button
            onClick={handleBackFromForm}
            variant="outline"
            className="border-white/15 bg-black/60 text-white/80 hover:text-white hover:bg-white/10"
          >
            <ArrowLeft className="w-4 h-4 mr-2" />
            Change Category
          </Button>
        </div>

        <motion.div
          key={normalizedCategory}
          initial={{ opacity: 0, y: 18 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.4 }}
          className="space-y-8"
        >
          {/* Header */}
          <div className="flex flex-col md:flex-row md:items-end md:justify-between gap-5">
            <div>
              <p className="text-xs font-sans font-bold uppercase tracking-[0.25em] text-brand-red mb-2">
                {isAmity ? 'Amity Student Pass' : 'Non-Amity Student Pass'} • {event.title}
              </p>
              <h1 className="font-display text-3xl sm:text-5xl font-bold text-white tracking-tight">
                {event.theme}
              </h1>
              <div className="flex flex-wrap items-center gap-x-6 gap-y-2 text-sm text-white/65 font-sans mt-3">
                <span className="inline-flex items-center gap-2">
                  <Calendar className="w-4 h-4 text-brand-red" />
                  {event.event_date}
                </span>
                <span className="inline-flex items-center gap-2">
                  <MapPin className="w-4 h-4 text-brand-red" />
                  {event.venue}
                </span>
              </div>
            </div>

            {event.is_paid && (
              <div className="rounded-xl border border-brand-red/35 bg-[#0A0A0A] px-5 py-3.5 shrink-0 md:text-right">
                <p className="text-[11px] font-sans uppercase tracking-wider text-white/50">
                  Registration Fee
                </p>
                <p className="font-display text-3xl font-bold text-brand-red">
                  {activeFeeDisplay}
                </p>
              </div>
            )}
          </div>

          {/* Event-Day Verification Notice */}
          <div className="rounded-xl border border-brand-red/30 bg-brand-red/10 p-4 sm:p-5 flex items-start gap-3.5">
            <IdCard className="w-5 h-5 text-brand-red shrink-0 mt-0.5" />
            <div className="font-sans text-sm text-white/85 leading-relaxed">
              <p className="font-bold text-white mb-0.5">Event-Day Verification Requirements</p>
              <p className="text-white/75 text-xs sm:text-sm">
                Please bring your <span className="text-white font-semibold">original, unmasked Aadhaar card</span>
                {isAmity ? (
                  <>
                    {' '}and your <span className="text-white font-semibold">Amity University college ID card</span>
                  </>
                ) : null}{' '}
                for verification at the entry gate. No document image uploads are required online.
              </p>
            </div>
          </div>

          {/* Registration Form */}
          <form
            onSubmit={handleSubmit}
            noValidate
            className="bg-[#0A0A0A] border border-white/10 rounded-2xl p-6 sm:p-8 space-y-6 shadow-2xl"
          >
            <div className="grid grid-cols-1 md:grid-cols-2 gap-5">
              {/* Full Name */}
              <div>
                <label className="text-white/85 font-sans text-sm font-medium mb-2 block">
                  {fieldCfg.name.label} <span className="text-brand-red">*</span>
                </label>
                <Input
                  type="text"
                  autoComplete="name"
                  value={formData.name}
                  onChange={(e) => handleFieldChange('name', e.target.value)}
                  className={inputBaseClass}
                  placeholder={isAmity ? 'Enter your full name' : 'Enter your full name'}
                />
                {fieldErrors.name && (
                  <p className="text-red-400 text-xs mt-1.5" role="alert">{fieldErrors.name}</p>
                )}
              </div>

              {/* Email */}
              <div>
                <label className="text-white/85 font-sans text-sm font-medium mb-2 block">
                  {fieldCfg.email.label} <span className="text-brand-red">*</span>
                </label>
                <Input
                  type="email"
                  autoComplete="email"
                  value={formData.email}
                  onChange={(e) => handleFieldChange('email', e.target.value)}
                  className={inputBaseClass}
                  placeholder="you@example.com"
                />
                {fieldErrors.email && (
                  <p className="text-red-400 text-xs mt-1.5" role="alert">{fieldErrors.email}</p>
                )}
              </div>

              {/* Mobile Number */}
              <div>
                <label className="text-white/85 font-sans text-sm font-medium mb-2 block">
                  {fieldCfg.contact_number.label} <span className="text-brand-red">*</span>
                </label>
                <Input
                  type="tel"
                  autoComplete="tel"
                  value={formData.contact_number}
                  onChange={(e) => handleFieldChange('contact_number', e.target.value)}
                  className={inputBaseClass}
                  placeholder="+91 9876543210"
                />
                {fieldErrors.contact_number && (
                  <p className="text-red-400 text-xs mt-1.5" role="alert">
                    {fieldErrors.contact_number}
                  </p>
                )}
              </div>

              {/* Aadhaar Number (Mandatory 12 digits, no upload) */}
              <div>
                <label className="text-white/85 font-sans text-sm font-medium mb-2 block">
                  {fieldCfg.aadhaar_number.label} <span className="text-brand-red">*</span>
                </label>
                <Input
                  type="text"
                  inputMode="numeric"
                  autoComplete="off"
                  maxLength={12}
                  value={formData.aadhaar_number}
                  onChange={(e) => handleAadhaarChange(e.target.value)}
                  className={`${inputBaseClass} font-mono tracking-wider`}
                  placeholder="123456789012"
                />
                {fieldErrors.aadhaar_number ? (
                  <p className="text-red-400 text-xs mt-1.5" role="alert">
                    {fieldErrors.aadhaar_number}
                  </p>
                ) : (
                  <p className="text-white/40 text-xs mt-1.5 font-sans">
                    Numbers only. Stored securely as a hashed reference; never displayed on your ticket.
                  </p>
                )}
              </div>

              {/* Date of Birth (Mandatory for Non-Amity, Configurable Optional for Amity) */}
              {showAmityDob && (
                <div>
                  <label className="text-white/85 font-sans text-sm font-medium mb-2 block">
                    {isAmity ? fieldCfg.dob_amity.label : fieldCfg.dob_external.label}{' '}
                    {isAmity ? (
                      <span className="text-white/40 text-xs font-normal">(optional)</span>
                    ) : (
                      <span className="text-brand-red">*</span>
                    )}
                  </label>
                  <Input
                    type="date"
                    value={formData.dob}
                    onChange={(e) => handleFieldChange('dob', e.target.value)}
                    className={inputBaseClass}
                  />
                  {fieldErrors.dob && (
                    <p className="text-red-400 text-xs mt-1.5" role="alert">{fieldErrors.dob}</p>
                  )}
                </div>
              )}

              {isAmity ? (
                <>
                  {/* Enrollment Number */}
                  <div>
                    <label className="text-white/85 font-sans text-sm font-medium mb-2 block">
                      {fieldCfg.enrollment_number.label} <span className="text-brand-red">*</span>
                    </label>
                    <Input
                      type="text"
                      value={formData.enrollment_number}
                      onChange={(e) => handleFieldChange('enrollment_number', e.target.value)}
                      className={inputBaseClass}
                      placeholder="A12345678"
                    />
                    {fieldErrors.enrollment_number && (
                      <p className="text-red-400 text-xs mt-1.5" role="alert">
                        {fieldErrors.enrollment_number}
                      </p>
                    )}
                  </div>

                  {/* Course */}
                  <div>
                    <label className="text-white/85 font-sans text-sm font-medium mb-2 block">
                      {fieldCfg.course.label} <span className="text-brand-red">*</span>
                    </label>
                    <Input
                      type="text"
                      value={formData.course}
                      onChange={(e) => handleFieldChange('course', e.target.value)}
                      className={inputBaseClass}
                      placeholder="B.Tech CSE"
                    />
                    {fieldErrors.course && (
                      <p className="text-red-400 text-xs mt-1.5" role="alert">{fieldErrors.course}</p>
                    )}
                  </div>

                  {/* School */}
                  <div>
                    <label className="text-white/85 font-sans text-sm font-medium mb-2 block">
                      {fieldCfg.school.label} <span className="text-brand-red">*</span>
                    </label>
                    <Input
                      type="text"
                      value={formData.school}
                      onChange={(e) => handleFieldChange('school', e.target.value)}
                      className={inputBaseClass}
                      placeholder="School of Engineering & Technology"
                    />
                    {fieldErrors.school && (
                      <p className="text-red-400 text-xs mt-1.5" role="alert">{fieldErrors.school}</p>
                    )}
                  </div>
                </>
              ) : (
                /* Institution / Organization */
                <div>
                  <label className="text-white/85 font-sans text-sm font-medium mb-2 block">
                    {fieldCfg.organization.label} <span className="text-brand-red">*</span>
                  </label>
                  <Input
                    type="text"
                    value={formData.organization}
                    onChange={(e) => handleFieldChange('organization', e.target.value)}
                    className={inputBaseClass}
                    placeholder="College, University, or Organization"
                  />
                  {fieldErrors.organization && (
                    <p className="text-red-400 text-xs mt-1.5" role="alert">
                      {fieldErrors.organization}
                    </p>
                  )}
                </div>
              )}
            </div>

            {/* Pass Benefits Summary before Payment */}
            <div className="pt-2">
              <PassIncludes compact benefits={eventConfig.benefits} />
            </div>

            {/* Payment Summary */}
            {event.is_paid && (
              <div className="border-t border-white/10 pt-6 space-y-3">
                <div className="bg-black/70 border border-brand-red/30 rounded-xl p-5 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
                  <div>
                    <h3 className="font-display text-xl font-bold text-white">
                      Payment Details
                    </h3>
                    <p className="text-white/55 font-sans text-xs mt-0.5">
                      {isAmity
                        ? 'Configured Amity Student Registration Fee (verified securely on server)'
                        : 'Configured Non-Amity Student Registration Fee (verified securely on server)'}
                    </p>
                  </div>
                  <div className="sm:text-right">
                    <span className="text-white/50 text-xs font-sans uppercase tracking-wider block">
                      Payable Amount
                    </span>
                    <span className="text-brand-red font-display font-bold text-3xl">
                      {activeFeeDisplay}
                    </span>
                  </div>
                </div>
                <p className="text-white/65 text-xs sm:text-sm leading-relaxed font-sans">
                  Submit your details to request a seat. Payment opens only after a seat is reserved;
                  your QR pass is issued after secure payment verification.
                </p>
              </div>
            )}

            {/* Inline Submit Error */}
            {(submitError || flow.error) && (
              <div className="bg-red-500/10 border border-red-500/40 rounded-xl p-4 flex items-start gap-3 text-red-300 text-sm font-sans">
                <AlertCircle className="w-5 h-5 text-red-400 shrink-0 mt-0.5" />
                <span role="alert">{submitError || flow.error}</span>
              </div>
            )}

            <div className="pt-2">
              <Button
                type="submit"
                disabled={submitting}
                className="w-full bg-brand-red hover:bg-brand-ember text-white font-bold py-6 text-base sm:text-lg rounded-xl transition-all disabled:opacity-60"
              >
                {submitting ? (
                  <span className="inline-flex items-center gap-2">
                    <Loader2 className="w-5 h-5 animate-spin" />
                    {eventConfig.waiting_screen.message}
                  </span>
                ) : event.is_paid ? (
                  `Continue to Payment • ${activeFeeDisplay}`
                ) : (
                  'Complete Registration'
                )}
              </Button>
            </div>
          </form>
        </motion.div>
      </div>

      <WaitingOverlay
        show={showOverlayError && Boolean(flow.error) && !submitting}
        message={eventConfig.waiting_screen.message}
        theme={eventConfig.waiting_screen.theme}
        error={flow.error}
        onRetry={() => {
          setShowOverlayError(false);
          const synthetic = { preventDefault: () => {} };
          handleSubmit(synthetic);
        }}
        onDismiss={() => setShowOverlayError(false)}
      />
    </div>
  );
};

export default RegisterForm;
