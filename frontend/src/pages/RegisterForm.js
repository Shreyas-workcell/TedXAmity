import { useState, useEffect, useCallback, useMemo } from 'react';
import { useParams, useNavigate } from 'react-router-dom';
import axios from 'axios';
import { motion, AnimatePresence } from 'framer-motion';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { TicketCard } from '@/components/TicketCard';
import { BACKEND_URL } from '@/lib/api';
import {
  ArrowLeft,
  CheckCircle2,
  GraduationCap,
  Briefcase,
  Calendar,
  MapPin,
  Users,
  AlertCircle,
  Loader2,
  CreditCard,
} from 'lucide-react';

const EMAIL_REGEX = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

const formatFeeDisplay = (feeAmount) => {
  if (!feeAmount) return 'Free';
  const trimmed = String(feeAmount).trim();
  if (/^\d+(\.\d+)?$/.test(trimmed)) {
    return `₹${trimmed}`;
  }
  return trimmed;
};

const RegisterForm = () => {
  const { eventId } = useParams();
  const navigate = useNavigate();
  const [event, setEvent] = useState(null);
  const [loading, setLoading] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [registrationResult, setRegistrationResult] = useState(null);
  const [submitError, setSubmitError] = useState('');
  const [fieldErrors, setFieldErrors] = useState({});

  const [participantCategory, setParticipantCategory] = useState('amity');

  const [formData, setFormData] = useState({
    name: '',
    enrollment_number: '',
    dob: '',
    contact_number: '',
    email: '',
    course: '',
    school: '',
    organization: '',
    selected_sessions: [],
    payment_receipt_url: '',
  });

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

  const handleCategoryChange = (category) => {
    if (category === participantCategory) return;
    setParticipantCategory(category);
    setFieldErrors({});
    setSubmitError('');
  };

  // External participant required fields check for dynamic fee reveal
  const isExternalDetailsComplete = useMemo(() => {
    if (participantCategory !== 'external') return false;
    return (
      formData.name.trim().length >= 2 &&
      EMAIL_REGEX.test(formData.email.trim()) &&
      formData.contact_number.trim().length >= 7 &&
      formData.organization.trim().length >= 2
    );
  }, [participantCategory, formData]);

  const validateForm = () => {
    const errors = {};
    if (!formData.name.trim()) {
      errors.name = 'Full name is required.';
    }
    if (!formData.email.trim() || !EMAIL_REGEX.test(formData.email.trim())) {
      errors.email = 'Please enter a valid email address.';
    }
    if (!formData.contact_number.trim() || formData.contact_number.trim().length < 7) {
      errors.contact_number = 'Please enter a valid mobile/contact number.';
    }

    if (participantCategory === 'amity') {
      if (!formData.enrollment_number.trim()) {
        errors.enrollment_number = 'Enrollment number is required.';
      }
      if (!formData.dob.trim()) {
        errors.dob = 'Date of birth is required.';
      }
      if (!formData.course.trim()) {
        errors.course = 'Course is required.';
      }
      if (!formData.school.trim()) {
        errors.school = 'School is required.';
      }
    } else {
      if (!formData.organization.trim()) {
        errors.organization = 'Organization or institution is required.';
      }
    }

    if (event?.is_paid && !formData.payment_receipt_url.trim()) {
      errors.payment_receipt_url = 'Payment receipt URL is required.';
    }

    setFieldErrors(errors);
    return Object.keys(errors).length === 0;
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    if (submitting) return;

    setSubmitError('');
    if (!validateForm()) {
      setSubmitError('Please fix the highlighted fields before submitting.');
      return;
    }

    setSubmitting(true);

    try {
      const payload = {
        event_id: eventId,
        participant_category: participantCategory,
        name: formData.name.trim(),
        email: formData.email.trim(),
        contact_number: formData.contact_number.trim(),
        selected_sessions: formData.selected_sessions,
        payment_receipt_url: formData.payment_receipt_url.trim(),
      };

      if (participantCategory === 'amity') {
        payload.enrollment_number = formData.enrollment_number.trim();
        payload.dob = formData.dob.trim();
        payload.course = formData.course.trim();
        payload.school = formData.school.trim();
      } else {
        payload.organization = formData.organization.trim();
      }

      const response = await axios.post(`${BACKEND_URL}/api/register`, payload);

      if (response.data?.status === 'success' && response.data?.uid) {
        setRegistrationResult(response.data);
      } else {
        setSubmitError('Registration could not be confirmed. Please try again.');
      }
    } catch (error) {
      console.error('Error submitting:', error);
      setSubmitError(
        error.response?.data?.detail || 'Registration failed. Please check your details and try again.'
      );
    } finally {
      setSubmitting(false);
    }
  };

  if (loading) {
    return (
      <div className="min-h-screen bg-black flex items-center justify-center">
        <div className="flex items-center gap-3 text-white/60 font-sans">
          <Loader2 className="w-5 h-5 animate-spin text-brand-red" />
          <span>Loading event details...</span>
        </div>
      </div>
    );
  }

  if (!event) {
    return (
      <div className="min-h-screen bg-black flex items-center justify-center px-6">
        <div className="text-center bg-[#0A0A0A] border border-white/10 rounded-2xl p-10 max-w-md w-full">
          <p className="text-white/70 font-sans text-lg mb-6">Event not found</p>
          <Button
            onClick={() => navigate('/register')}
            variant="outline"
            className="border-white/20 text-white hover:bg-white/10"
          >
            Back to Events
          </Button>
        </div>
      </div>
    );
  }

  if (registrationResult) {
    return (
      <div className="min-h-screen bg-black py-16 px-4 sm:px-6">
        <div className="max-w-4xl mx-auto">
          <motion.div
            initial={{ opacity: 0, y: 20 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.5 }}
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
              <p className="text-white/70 font-sans max-w-xl mx-auto">
                You are registered for{' '}
                <span className="text-white font-semibold">
                  {event.title} — {event.theme}
                </span>
                . Save your unique registration pass below for entry.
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
                    ? 'External Participant'
                    : 'Amity Student'}
                </p>
              </div>
            </div>

            {/* Downloadable Two-Tone QR Ticket */}
            <TicketCard registration={registrationResult} event={event} />

            <div className="pt-2 flex justify-center">
              <Button
                onClick={() => navigate('/')}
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

  const inputBaseClass =
    'bg-black/80 border-white/15 text-white placeholder:text-white/30 focus:border-brand-red focus-visible:ring-brand-red/30 h-11 rounded-lg transition-colors';

  const feeDisplay = formatFeeDisplay(event.fee_amount);

  return (
    <div className="min-h-screen bg-black py-14 sm:py-20 px-4 sm:px-6">
      <div className="max-w-3xl mx-auto">
        <Button
          onClick={() => navigate('/register')}
          variant="outline"
          className="mb-8 border-white/15 text-white/80 hover:text-white hover:bg-white/10"
        >
          <ArrowLeft className="w-4 h-4 mr-2" />
          Back to Events
        </Button>

        <motion.div
          initial={{ opacity: 0, y: 24 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.5 }}
        >
          {/* Event Header */}
          <div className="mb-8">
            <p className="text-xs font-sans font-bold uppercase tracking-[0.25em] text-brand-red mb-3">
              Event Registration
            </p>
            <h1 className="font-display text-4xl sm:text-5xl lg:text-6xl font-bold text-white tracking-tight mb-4">
              {event.title}: <span className="text-brand-red">{event.theme}</span>
            </h1>
            <div className="flex flex-wrap items-center gap-x-6 gap-y-2 text-sm text-white/65 font-sans">
              <span className="inline-flex items-center gap-2">
                <Calendar className="w-4 h-4 text-brand-red" />
                {event.event_date}
              </span>
              <span className="inline-flex items-center gap-2">
                <MapPin className="w-4 h-4 text-brand-red" />
                {event.venue}
              </span>
              <span className="inline-flex items-center gap-2">
                <Users className="w-4 h-4 text-brand-red" />
                {event.seats_filled} / {event.total_seats} registered
              </span>
            </div>
          </div>

          <form
            onSubmit={handleSubmit}
            noValidate
            className="bg-[#0A0A0A] border border-white/10 rounded-2xl p-6 sm:p-8 space-y-8 shadow-2xl"
          >
            {/* Participant Category Selector */}
            <div className="space-y-3">
              <label className="text-white font-sans font-semibold text-base block">
                Are you associated with Amity University?
              </label>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <button
                  type="button"
                  onClick={() => handleCategoryChange('amity')}
                  className={`flex items-center gap-3.5 p-4 rounded-xl border text-left transition-all duration-200 ${
                    participantCategory === 'amity'
                      ? 'bg-brand-red/12 border-brand-red text-white shadow-[0_0_20px_rgba(230,43,30,0.12)]'
                      : 'bg-black/60 border-white/15 text-white/70 hover:border-white/30 hover:text-white'
                  }`}
                >
                  <div
                    className={`w-10 h-10 rounded-lg flex items-center justify-center shrink-0 ${
                      participantCategory === 'amity'
                        ? 'bg-brand-red text-white'
                        : 'bg-white/10 text-white/60'
                    }`}
                  >
                    <GraduationCap className="w-5 h-5" />
                  </div>
                  <div>
                    <p className="font-sans font-bold text-sm tracking-wide">
                      YES — Amity Student
                    </p>
                    <p className="font-sans text-xs text-white/55 mt-0.5">
                      Register with your Amity enrollment details
                    </p>
                  </div>
                </button>

                <button
                  type="button"
                  onClick={() => handleCategoryChange('external')}
                  className={`flex items-center gap-3.5 p-4 rounded-xl border text-left transition-all duration-200 ${
                    participantCategory === 'external'
                      ? 'bg-brand-red/12 border-brand-red text-white shadow-[0_0_20px_rgba(230,43,30,0.12)]'
                      : 'bg-black/60 border-white/15 text-white/70 hover:border-white/30 hover:text-white'
                  }`}
                >
                  <div
                    className={`w-10 h-10 rounded-lg flex items-center justify-center shrink-0 ${
                      participantCategory === 'external'
                        ? 'bg-brand-red text-white'
                        : 'bg-white/10 text-white/60'
                    }`}
                  >
                    <Briefcase className="w-5 h-5" />
                  </div>
                  <div>
                    <p className="font-sans font-bold text-sm tracking-wide">
                      NO — External Participant
                    </p>
                    <p className="font-sans text-xs text-white/55 mt-0.5">
                      Guests, professionals & other institutions
                    </p>
                  </div>
                </button>
              </div>
            </div>

            <div className="border-t border-white/10" />

            {/* Dynamic Category Fields */}
            <AnimatePresence mode="wait">
              {participantCategory === 'amity' ? (
                <motion.div
                  key="amity-fields"
                  initial={{ opacity: 0, y: 8 }}
                  animate={{ opacity: 1, y: 0 }}
                  exit={{ opacity: 0, y: -8 }}
                  transition={{ duration: 0.2 }}
                  className="grid grid-cols-1 md:grid-cols-2 gap-5"
                >
                  <div>
                    <label className="text-white/85 font-sans text-sm font-medium mb-2 block">
                      Full Name <span className="text-brand-red">*</span>
                    </label>
                    <Input
                      type="text"
                      value={formData.name}
                      onChange={(e) => handleFieldChange('name', e.target.value)}
                      className={inputBaseClass}
                      placeholder="John Doe"
                    />
                    {fieldErrors.name && (
                      <p className="text-red-400 text-xs mt-1.5">{fieldErrors.name}</p>
                    )}
                  </div>

                  <div>
                    <label className="text-white/85 font-sans text-sm font-medium mb-2 block">
                      Enrollment Number <span className="text-brand-red">*</span>
                    </label>
                    <Input
                      type="text"
                      value={formData.enrollment_number}
                      onChange={(e) => handleFieldChange('enrollment_number', e.target.value)}
                      className={inputBaseClass}
                      placeholder="A12345678"
                    />
                    {fieldErrors.enrollment_number && (
                      <p className="text-red-400 text-xs mt-1.5">
                        {fieldErrors.enrollment_number}
                      </p>
                    )}
                  </div>

                  <div>
                    <label className="text-white/85 font-sans text-sm font-medium mb-2 block">
                      Date of Birth <span className="text-brand-red">*</span>
                    </label>
                    <Input
                      type="date"
                      value={formData.dob}
                      onChange={(e) => handleFieldChange('dob', e.target.value)}
                      className={inputBaseClass}
                    />
                    {fieldErrors.dob && (
                      <p className="text-red-400 text-xs mt-1.5">{fieldErrors.dob}</p>
                    )}
                  </div>

                  <div>
                    <label className="text-white/85 font-sans text-sm font-medium mb-2 block">
                      Contact Number <span className="text-brand-red">*</span>
                    </label>
                    <Input
                      type="tel"
                      value={formData.contact_number}
                      onChange={(e) => handleFieldChange('contact_number', e.target.value)}
                      className={inputBaseClass}
                      placeholder="+91 9876543210"
                    />
                    {fieldErrors.contact_number && (
                      <p className="text-red-400 text-xs mt-1.5">
                        {fieldErrors.contact_number}
                      </p>
                    )}
                  </div>

                  <div>
                    <label className="text-white/85 font-sans text-sm font-medium mb-2 block">
                      Email <span className="text-brand-red">*</span>
                    </label>
                    <Input
                      type="email"
                      value={formData.email}
                      onChange={(e) => handleFieldChange('email', e.target.value)}
                      className={inputBaseClass}
                      placeholder="john@example.com"
                    />
                    {fieldErrors.email && (
                      <p className="text-red-400 text-xs mt-1.5">{fieldErrors.email}</p>
                    )}
                  </div>

                  <div>
                    <label className="text-white/85 font-sans text-sm font-medium mb-2 block">
                      Course <span className="text-brand-red">*</span>
                    </label>
                    <Input
                      type="text"
                      value={formData.course}
                      onChange={(e) => handleFieldChange('course', e.target.value)}
                      className={inputBaseClass}
                      placeholder="B.Tech CSE"
                    />
                    {fieldErrors.course && (
                      <p className="text-red-400 text-xs mt-1.5">{fieldErrors.course}</p>
                    )}
                  </div>

                  <div className="md:col-span-2">
                    <label className="text-white/85 font-sans text-sm font-medium mb-2 block">
                      School <span className="text-brand-red">*</span>
                    </label>
                    <Input
                      type="text"
                      value={formData.school}
                      onChange={(e) => handleFieldChange('school', e.target.value)}
                      className={inputBaseClass}
                      placeholder="School of Engineering & Technology"
                    />
                    {fieldErrors.school && (
                      <p className="text-red-400 text-xs mt-1.5">{fieldErrors.school}</p>
                    )}
                  </div>
                </motion.div>
              ) : (
                <motion.div
                  key="external-fields"
                  initial={{ opacity: 0, y: 8 }}
                  animate={{ opacity: 1, y: 0 }}
                  exit={{ opacity: 0, y: -8 }}
                  transition={{ duration: 0.2 }}
                  className="grid grid-cols-1 md:grid-cols-2 gap-5"
                >
                  <div>
                    <label className="text-white/85 font-sans text-sm font-medium mb-2 block">
                      Full Name <span className="text-brand-red">*</span>
                    </label>
                    <Input
                      type="text"
                      value={formData.name}
                      onChange={(e) => handleFieldChange('name', e.target.value)}
                      className={inputBaseClass}
                      placeholder="Jane Smith"
                    />
                    {fieldErrors.name && (
                      <p className="text-red-400 text-xs mt-1.5">{fieldErrors.name}</p>
                    )}
                  </div>

                  <div>
                    <label className="text-white/85 font-sans text-sm font-medium mb-2 block">
                      Email Address <span className="text-brand-red">*</span>
                    </label>
                    <Input
                      type="email"
                      value={formData.email}
                      onChange={(e) => handleFieldChange('email', e.target.value)}
                      className={inputBaseClass}
                      placeholder="jane@organization.com"
                    />
                    {fieldErrors.email && (
                      <p className="text-red-400 text-xs mt-1.5">{fieldErrors.email}</p>
                    )}
                  </div>

                  <div>
                    <label className="text-white/85 font-sans text-sm font-medium mb-2 block">
                      Mobile Number <span className="text-brand-red">*</span>
                    </label>
                    <Input
                      type="tel"
                      value={formData.contact_number}
                      onChange={(e) => handleFieldChange('contact_number', e.target.value)}
                      className={inputBaseClass}
                      placeholder="+91 9876543210"
                    />
                    {fieldErrors.contact_number && (
                      <p className="text-red-400 text-xs mt-1.5">
                        {fieldErrors.contact_number}
                      </p>
                    )}
                  </div>

                  <div>
                    <label className="text-white/85 font-sans text-sm font-medium mb-2 block">
                      Organization / Institution <span className="text-brand-red">*</span>
                    </label>
                    <Input
                      type="text"
                      value={formData.organization}
                      onChange={(e) => handleFieldChange('organization', e.target.value)}
                      className={inputBaseClass}
                      placeholder="Company, University, or Independent"
                    />
                    {fieldErrors.organization && (
                      <p className="text-red-400 text-xs mt-1.5">
                        {fieldErrors.organization}
                      </p>
                    )}
                  </div>
                </motion.div>
              )}
            </AnimatePresence>

            {/* Payment Section */}
            {event.is_paid && (
              <div className="border-t border-white/10 pt-6 space-y-5">
                {participantCategory === 'external' && !isExternalDetailsComplete ? (
                  <div className="bg-black/60 border border-white/10 rounded-xl p-5 flex items-center gap-3 text-white/60 text-sm font-sans">
                    <CreditCard className="w-5 h-5 text-brand-red shrink-0" />
                    <span>
                      Complete all required participant details above to view the payable
                      registration amount and payment instructions.
                    </span>
                  </div>
                ) : (
                  <motion.div
                    initial={{ opacity: 0, y: 6 }}
                    animate={{ opacity: 1, y: 0 }}
                    className="space-y-5"
                  >
                    <div className="bg-black/70 border border-brand-red/30 rounded-xl p-5 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
                      <div>
                        <h3 className="font-display text-xl font-bold text-white">
                          Payment Details
                        </h3>
                        <p className="text-white/55 font-sans text-xs mt-0.5">
                          {participantCategory === 'external'
                            ? 'Applicable External Participant Registration Fee'
                            : 'Applicable Amity Student Registration Fee'}
                        </p>
                      </div>
                      <div className="sm:text-right">
                        <span className="text-white/50 text-xs font-sans uppercase tracking-wider block">
                          Payable Amount
                        </span>
                        <span className="text-brand-red font-display font-bold text-3xl">
                          {feeDisplay}
                        </span>
                      </div>
                    </div>

                    {event.upi_id && (
                      <p className="text-white/70 font-sans text-sm bg-white/5 border border-white/10 rounded-lg px-4 py-2.5">
                        UPI ID: <span className="text-white font-mono">{event.upi_id}</span>
                      </p>
                    )}

                    <div>
                      <label className="text-white/85 font-sans text-sm font-medium mb-2 block">
                        Payment Receipt URL <span className="text-brand-red">*</span>
                      </label>
                      <Input
                        type="url"
                        value={formData.payment_receipt_url}
                        onChange={(e) =>
                          handleFieldChange('payment_receipt_url', e.target.value)
                        }
                        className={inputBaseClass}
                        placeholder="https://drive.google.com/..."
                      />
                      {fieldErrors.payment_receipt_url && (
                        <p className="text-red-400 text-xs mt-1.5">
                          {fieldErrors.payment_receipt_url}
                        </p>
                      )}
                      <p className="text-white/45 text-xs mt-2 font-sans">
                        Upload your payment receipt to Google Drive and paste the shareable link.
                      </p>
                    </div>
                  </motion.div>
                )}
              </div>
            )}

            {/* Inline Submit Error */}
            {submitError && (
              <div className="bg-red-500/10 border border-red-500/40 rounded-xl p-4 flex items-start gap-3 text-red-300 text-sm font-sans">
                <AlertCircle className="w-5 h-5 text-red-400 shrink-0 mt-0.5" />
                <span>{submitError}</span>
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
                    Generating Your Pass...
                  </span>
                ) : (
                  'Complete Registration'
                )}
              </Button>
            </div>
          </form>
        </motion.div>
      </div>
    </div>
  );
};

export default RegisterForm;
