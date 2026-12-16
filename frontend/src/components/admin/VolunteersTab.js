import { useCallback, useEffect, useMemo, useState } from 'react';
import axios from 'axios';
import { BACKEND_URL } from '@/lib/api';

const emptyForm = {
  name: '',
  phone_number: '',
  college_email: '',
  enrollment_number: '',
  temporary_password: '',
};

const VolunteersTab = ({ token }) => {
  const [volunteers, setVolunteers] = useState([]);
  const [form, setForm] = useState(emptyForm);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState('');
  const [error, setError] = useState('');
  const [temporaryPasswordToShare, setTemporaryPasswordToShare] = useState('');

  const requestConfig = useMemo(
    () => ({ headers: { Authorization: `Bearer ${token}` } }),
    [token],
  );

  const loadVolunteers = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      const response = await axios.get(`${BACKEND_URL}/api/admin/volunteers`, requestConfig);
      setVolunteers(response.data);
    } catch (loadError) {
      console.error('Could not load volunteers:', loadError);
      setError(loadError.response?.data?.detail || 'Could not load the volunteer roster.');
    } finally {
      setLoading(false);
    }
  }, [requestConfig]);

  useEffect(() => {
    loadVolunteers();
  }, [loadVolunteers]);

  const handleSubmit = async (event) => {
    event.preventDefault();
    setSaving(true);
    setMessage('');
    setError('');
    try {
      await axios.post(`${BACKEND_URL}/api/admin/volunteers`, form, requestConfig);
      setTemporaryPasswordToShare(form.temporary_password);
      setForm(emptyForm);
      setMessage('Volunteer assigned. Share the temporary password securely; they must change it at first login.');
      await loadVolunteers();
    } catch (saveError) {
      console.error('Could not create volunteer:', saveError);
      setError(saveError.response?.data?.detail || 'Could not create volunteer.');
    } finally {
      setSaving(false);
    }
  };

  const toggleActive = async (volunteer) => {
    const action = volunteer.is_active ? 'deactivate' : 'reactivate';
    if (!window.confirm(`Are you sure you want to ${action} ${volunteer.name}?`)) return;

    setError('');
    try {
      await axios.patch(
        `${BACKEND_URL}/api/admin/volunteers/${volunteer.id}`,
        { is_active: !volunteer.is_active },
        requestConfig,
      );
      await loadVolunteers();
    } catch (updateError) {
      console.error('Could not update volunteer:', updateError);
      setError(updateError.response?.data?.detail || 'Could not update volunteer access.');
    }
  };

  const updateField = (field) => (event) => {
    setForm((current) => ({ ...current, [field]: event.target.value }));
  };

  const copyTemporaryPassword = async () => {
    try {
      await navigator.clipboard.writeText(temporaryPasswordToShare);
      setMessage('Temporary password copied. Share it securely, then clear it from this screen.');
    } catch (copyError) {
      console.error('Could not copy the temporary password:', copyError);
      setError('Could not copy the password. Select and copy it manually.');
    }
  };

  return (
    <div className="space-y-6">
      <section className="bg-[#0A0A0A] border border-white/10 rounded-xl p-6">
        <h2 className="text-xl font-bold mb-1">Assign a volunteer</h2>
        <p className="text-white/50 text-sm mb-5">
          Volunteers can access only the scanner. Their temporary password is stored as a hash and must be changed at first login.
        </p>
        <form onSubmit={handleSubmit} className="grid gap-4 md:grid-cols-2">
          <label className="text-sm text-white/70">
            Full name
            <input
              value={form.name}
              onChange={updateField('name')}
              required
              autoComplete="name"
              className="mt-2 w-full bg-black border border-white/20 rounded-lg px-3 py-3 text-white"
            />
          </label>
          <label className="text-sm text-white/70">
            Phone number
            <input
              type="tel"
              value={form.phone_number}
              onChange={updateField('phone_number')}
              required
              autoComplete="tel"
              className="mt-2 w-full bg-black border border-white/20 rounded-lg px-3 py-3 text-white"
            />
          </label>
          <label className="text-sm text-white/70">
            College email
            <input
              type="email"
              value={form.college_email}
              onChange={updateField('college_email')}
              required
              autoComplete="email"
              className="mt-2 w-full bg-black border border-white/20 rounded-lg px-3 py-3 text-white"
            />
          </label>
          <label className="text-sm text-white/70">
            Enrollment / SEN number
            <input
              value={form.enrollment_number}
              onChange={updateField('enrollment_number')}
              required
              className="mt-2 w-full bg-black border border-white/20 rounded-lg px-3 py-3 text-white"
            />
          </label>
          <label className="text-sm text-white/70 md:col-span-2">
            Temporary password (at least 12 characters)
            <input
              type="password"
              value={form.temporary_password}
              onChange={updateField('temporary_password')}
              minLength={12}
              maxLength={72}
              required
              autoComplete="new-password"
              className="mt-2 w-full bg-black border border-white/20 rounded-lg px-3 py-3 text-white"
            />
          </label>
          <div className="md:col-span-2">
            <button
              type="submit"
              disabled={saving}
              className="px-5 py-3 rounded-lg bg-brand-red hover:bg-brand-ember disabled:opacity-50 font-semibold"
            >
              {saving ? 'Assigning…' : 'Assign volunteer'}
            </button>
          </div>
        </form>
        {message && <p role="status" className="text-green-400 text-sm mt-4">{message}</p>}
        {error && <p role="alert" className="text-red-400 text-sm mt-4">{error}</p>}
        {temporaryPasswordToShare && (
          <div className="mt-5 rounded-lg border border-amber-500/30 bg-amber-500/5 p-4">
            <label className="block text-amber-300 text-sm">
              Temporary password to share securely
              <input
                type="text"
                readOnly
                value={temporaryPasswordToShare}
                className="mt-2 w-full bg-black border border-white/20 rounded-lg px-3 py-3 text-white font-mono"
              />
            </label>
            <div className="flex gap-3 mt-3">
              <button type="button" onClick={copyTemporaryPassword} className="px-4 py-2 rounded-lg bg-white/10 hover:bg-white/20 text-sm">
                Copy
              </button>
              <button type="button" onClick={() => setTemporaryPasswordToShare('')} className="px-4 py-2 rounded-lg bg-white/10 hover:bg-white/20 text-sm">
                Clear
              </button>
            </div>
          </div>
        )}
      </section>

      <section className="bg-[#0A0A0A] border border-white/10 rounded-xl p-6">
        <div className="flex items-center justify-between gap-4 mb-4">
          <div>
            <h2 className="text-xl font-bold">Volunteer roster</h2>
            <p className="text-white/50 text-sm mt-1">{volunteers.length} volunteer account(s)</p>
          </div>
          <button type="button" onClick={loadVolunteers} className="px-4 py-2 rounded-lg bg-white/10 hover:bg-white/20">
            Refresh
          </button>
        </div>
        {loading ? (
          <p className="text-white/50">Loading volunteers…</p>
        ) : volunteers.length === 0 ? (
          <p className="text-white/50">No volunteers have been assigned yet.</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="text-white/45 border-b border-white/10">
                <tr>
                  <th className="py-3 pr-4">Name / college email</th>
                  <th className="py-3 pr-4">Phone</th>
                  <th className="py-3 pr-4">Enrollment / SEN</th>
                  <th className="py-3 pr-4">Access</th>
                  <th className="py-3">Action</th>
                </tr>
              </thead>
              <tbody>
                {volunteers.map((volunteer) => (
                  <tr key={volunteer.id} className="border-b border-white/5">
                    <td className="py-3 pr-4">
                      <p className="font-medium">{volunteer.name}</p>
                      <p className="text-white/45 text-xs mt-1">{volunteer.college_email}</p>
                    </td>
                    <td className="py-3 pr-4">{volunteer.phone_number}</td>
                    <td className="py-3 pr-4">{volunteer.enrollment_number}</td>
                    <td className={`py-3 pr-4 ${volunteer.is_active ? 'text-green-400' : 'text-red-400'}`}>
                      {volunteer.is_active ? 'Active' : 'Inactive'}
                      {volunteer.must_change_password && <span className="block text-xs text-amber-400">Password change required</span>}
                    </td>
                    <td className="py-3">
                      <button
                        type="button"
                        onClick={() => toggleActive(volunteer)}
                        className="text-xs px-3 py-2 rounded-lg bg-white/10 hover:bg-white/20"
                      >
                        {volunteer.is_active ? 'Deactivate' : 'Reactivate'}
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
};

export default VolunteersTab;
