export const DEFAULT_EVENT_CONFIG = {
  public_visible: true,
  registration_open: true,
  registration_opens: '',
  registration_closes: '',
  categories: {
    amity: { enabled: true },
    external: { enabled: true },
  },
  benefits: [
    {
      title: 'Free Lunch',
      description: 'Complimentary meal provided during the event',
      icon: 'utensils',
    },
    {
      title: 'Complimentary Goodies',
      description: 'Exclusive event merchandise & takeaways',
      icon: 'gift',
    },
  ],
  ticket: {
    heading: 'Official Event Pass',
    subtitle: '',
    primary_color: '#E62B1E',
    secondary_color: '#0A0A0A',
    background_color: '#FFFFFF',
    logo_url: '',
    admission_note: 'Present this QR pass at the entry gate with your original, unmasked Aadhaar card.',
  },
  waiting_screen: {
    message: 'Securing your TEDx seat...',
    theme: 'tedx-dark',
    success_message: 'Save your unique registration pass below for event-day check-in.',
  },
  form: {
    fields: {
      name: { enabled: true, label: 'Full Name', mandatory: true },
      email: { enabled: true, label: 'Email Address', mandatory: true },
      contact_number: { enabled: true, label: 'Mobile Number', mandatory: true },
      aadhaar_number: { enabled: true, label: 'Aadhaar Number (12 digits)', mandatory: true },
      dob_amity: { enabled: true, label: 'Date of Birth', mandatory: false },
      dob_external: { enabled: true, label: 'Date of Birth', mandatory: true },
      enrollment_number: { enabled: true, label: 'Enrollment Number', mandatory: true },
      course: { enabled: true, label: 'Course', mandatory: true },
      school: { enabled: true, label: 'School', mandatory: true },
      organization: { enabled: true, label: 'Institution / Organization', mandatory: true },
    },
  },
};

export const BENEFIT_ICON_OPTIONS = [
  { value: 'utensils', label: 'Utensils (Food/Lunch)' },
  { value: 'gift', label: 'Gift (Goodies)' },
  { value: 'ticket', label: 'Ticket (Access)' },
  { value: 'sparkles', label: 'Sparkles (Special)' },
  { value: 'star', label: 'Star (Featured)' },
  { value: 'check', label: 'Checkmark (Included)' },
  { value: 'music', label: 'Music (Performance)' },
  { value: 'coffee', label: 'Coffee (Refreshments)' },
  { value: 'award', label: 'Award (Certificate)' },
  { value: 'heart', label: 'Heart (Hospitality)' },
];

export const WAITING_THEME_OPTIONS = [
  { value: 'tedx-dark', label: 'TEDx Dark (Red Glow)' },
  { value: 'crimson-pulse', label: 'Crimson Pulse' },
  { value: 'minimal-black', label: 'Minimal Black' },
];

export const getEventConfig = (event) => {
  const raw = event?.event_config;
  if (!raw || typeof raw !== 'object') {
    return DEFAULT_EVENT_CONFIG;
  }

  return {
    public_visible:
      typeof raw.public_visible === 'boolean' ? raw.public_visible : DEFAULT_EVENT_CONFIG.public_visible,
    registration_open:
      typeof raw.registration_open === 'boolean'
        ? raw.registration_open
        : DEFAULT_EVENT_CONFIG.registration_open,
    registration_opens: typeof raw.registration_opens === 'string' ? raw.registration_opens : '',
    registration_closes: typeof raw.registration_closes === 'string' ? raw.registration_closes : '',
    categories: {
      amity: {
        enabled:
          typeof raw.categories?.amity?.enabled === 'boolean'
            ? raw.categories.amity.enabled
            : DEFAULT_EVENT_CONFIG.categories.amity.enabled,
      },
      external: {
        enabled:
          typeof raw.categories?.external?.enabled === 'boolean'
            ? raw.categories.external.enabled
            : DEFAULT_EVENT_CONFIG.categories.external.enabled,
      },
    },
    benefits: Array.isArray(raw.benefits) ? raw.benefits : DEFAULT_EVENT_CONFIG.benefits,
    ticket: {
      ...DEFAULT_EVENT_CONFIG.ticket,
      ...(raw.ticket && typeof raw.ticket === 'object' ? raw.ticket : {}),
    },
    waiting_screen: {
      ...DEFAULT_EVENT_CONFIG.waiting_screen,
      ...(raw.waiting_screen && typeof raw.waiting_screen === 'object' ? raw.waiting_screen : {}),
    },
    form: {
      fields: Object.fromEntries(
        Object.entries(DEFAULT_EVENT_CONFIG.form.fields).map(([key, def]) => [
          key,
          {
            ...def,
            ...(raw.form?.fields?.[key] || {}),
            enabled: def.mandatory
              ? true
              : typeof raw.form?.fields?.[key]?.enabled === 'boolean'
                ? raw.form.fields[key].enabled
                : def.enabled,
            mandatory: def.mandatory,
          },
        ])
      ),
    },
  };
};
