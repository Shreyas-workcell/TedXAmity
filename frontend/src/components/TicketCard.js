import { useState } from 'react';
import { Calendar, MapPin, Download, FileText, Ticket, ShieldCheck } from 'lucide-react';
import { Button } from '@/components/ui/button';

/**
 * Loads an image URL via fetch -> Blob -> ObjectURL to avoid CORS canvas tainting.
 */
const loadImageForCanvas = async (url) => {
  const response = await fetch(url);
  if (!response.ok) {
    throw new Error('Failed to load QR image');
  }
  const blob = await response.blob();
  const objectUrl = URL.createObjectURL(blob);

  return new Promise((resolve, reject) => {
    const img = new Image();
    img.onload = () => {
      URL.revokeObjectURL(objectUrl);
      resolve(img);
    };
    img.onerror = (err) => {
      URL.revokeObjectURL(objectUrl);
      reject(err);
    };
    img.src = objectUrl;
  });
};

/**
 * Renders a high-resolution (1400x560) two-tone TEDx ticket onto an HTML5 canvas.
 */
const renderTicketCanvas = async ({ registration, event }) => {
  const width = 1400;
  const height = 560;
  const splitX = 920;

  const canvas = document.createElement('canvas');
  canvas.width = width;
  canvas.height = height;
  const ctx = canvas.getContext('2d');

  // Left section: TEDx Red
  ctx.fillStyle = '#E62B1E';
  ctx.fillRect(0, 0, splitX, height);

  // Subtle dark accent bar on far left
  ctx.fillStyle = '#0A0A0A';
  ctx.fillRect(0, 0, 18, height);

  // Right section: Crisp White
  ctx.fillStyle = '#FFFFFF';
  ctx.fillRect(splitX, 0, width - splitX, height);

  // Perforated vertical divider
  ctx.save();
  ctx.strokeStyle = 'rgba(0, 0, 0, 0.22)';
  ctx.lineWidth = 3;
  ctx.setLineDash([10, 10]);
  ctx.beginPath();
  ctx.moveTo(splitX, 24);
  ctx.lineTo(splitX, height - 24);
  ctx.stroke();
  ctx.restore();

  // Ticket notches at top & bottom of divider
  ctx.fillStyle = '#000000';
  ctx.beginPath();
  ctx.arc(splitX, 0, 20, 0, Math.PI * 2);
  ctx.fill();
  ctx.beginPath();
  ctx.arc(splitX, height, 20, 0, Math.PI * 2);
  ctx.fill();

  // Left Panel Typography
  ctx.fillStyle = 'rgba(255, 255, 255, 0.85)';
  ctx.font = 'bold 20px sans-serif';
  ctx.fillText('OFFICIAL EVENT PASS', 64, 72);

  ctx.fillStyle = '#FFFFFF';
  ctx.font = 'bold 54px Georgia, serif';
  const titleText = event?.title || 'TEDx Event';
  ctx.fillText(titleText, 64, 142, splitX - 110);

  if (event?.theme) {
    ctx.fillStyle = 'rgba(255, 255, 255, 0.92)';
    ctx.font = '600 28px sans-serif';
    ctx.fillText(event.theme, 64, 190, splitX - 110);
  }

  // Divider line
  ctx.fillStyle = 'rgba(255, 255, 255, 0.3)';
  ctx.fillRect(64, 224, splitX - 128, 2);

  // Attendee Info
  const categoryLabel =
    registration.participant_category === 'external'
      ? 'EXTERNAL PARTICIPANT'
      : 'AMITY STUDENT';

  ctx.fillStyle = 'rgba(255, 255, 255, 0.8)';
  ctx.font = 'bold 16px sans-serif';
  ctx.fillText('ATTENDEE', 64, 272);
  ctx.fillText('CATEGORY', 500, 272);

  ctx.fillStyle = '#FFFFFF';
  ctx.font = 'bold 30px sans-serif';
  ctx.fillText(registration.name || '', 64, 314, 410);
  ctx.font = 'bold 22px sans-serif';
  ctx.fillText(categoryLabel, 500, 312, 360);

  // Event Date & Venue
  ctx.fillStyle = 'rgba(255, 255, 255, 0.8)';
  ctx.font = 'bold 16px sans-serif';
  ctx.fillText('DATE', 64, 386);
  ctx.fillText('VENUE', 500, 386);

  ctx.fillStyle = '#FFFFFF';
  ctx.font = '600 24px sans-serif';
  ctx.fillText(event?.event_date || 'TBA', 64, 424, 410);
  ctx.fillText(event?.venue || 'TBA', 500, 424, 360);

  // UID badge at bottom left
  ctx.fillStyle = '#0A0A0A';
  ctx.fillRect(64, 464, 390, 56);
  ctx.fillStyle = '#FFFFFF';
  ctx.font = 'bold 24px monospace';
  ctx.fillText(registration.uid || '', 84, 500);

  // Right Panel: QR Code
  const qrSize = 330;
  const qrX = splitX + (width - splitX - qrSize) / 2;
  const qrY = 74;

  const qrImg = await loadImageForCanvas(registration.qr_ticket_url);
  ctx.drawImage(qrImg, qrX, qrY, qrSize, qrSize);

  ctx.fillStyle = '#111111';
  ctx.font = 'bold 22px monospace';
  ctx.textAlign = 'center';
  ctx.fillText(registration.uid || '', splitX + (width - splitX) / 2, 446);

  ctx.fillStyle = '#555555';
  ctx.font = '600 16px sans-serif';
  ctx.fillText('SCAN AT ENTRY GATE', splitX + (width - splitX) / 2, 482);
  ctx.textAlign = 'left';

  return canvas;
};

/**
 * Creates a minimal, standards-compliant PDF 1.4 blob embedding a JPEG image of the ticket.
 */
const buildPdfFromJpegDataUrl = (jpegDataUrl, imgWidth, imgHeight) => {
  const base64 = jpegDataUrl.split(',')[1];
  const binaryStr = atob(base64);
  const imgBytes = new Uint8Array(binaryStr.length);
  for (let i = 0; i < binaryStr.length; i += 1) {
    imgBytes[i] = binaryStr.charCodeAt(i);
  }

  // Landscape A4-ish page sized cleanly around the ticket (in points)
  const pageW = 792;
  const pageH = 360;
  const margin = 24;
  const drawW = pageW - margin * 2;
  const drawH = (imgHeight / imgWidth) * drawW;
  const drawY = (pageH - drawH) / 2;

  const encoder = new TextEncoder();
  const chunks = [];
  const offsets = [0];
  let byteLen = 0;

  const pushStr = (str) => {
    const bytes = encoder.encode(str);
    chunks.push(bytes);
    byteLen += bytes.length;
  };
  const pushBytes = (bytes) => {
    chunks.push(bytes);
    byteLen += bytes.length;
  };

  pushStr('%PDF-1.4\n');

  // 1: Catalog
  offsets.push(byteLen);
  pushStr('1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n');

  // 2: Pages
  offsets.push(byteLen);
  pushStr('2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n');

  // 3: Page
  offsets.push(byteLen);
  pushStr(
    `3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 ${pageW} ${pageH}] /Resources << /XObject << /Im0 4 0 R >> >> /Contents 5 0 R >>\nendobj\n`
  );

  // 4: Image XObject
  offsets.push(byteLen);
  pushStr(
    `4 0 obj\n<< /Type /XObject /Subtype /Image /Width ${imgWidth} /Height ${imgHeight} /ColorSpace /DeviceRGB /BitsPerComponent 8 /Filter /DCTDecode /Length ${imgBytes.length} >>\nstream\n`
  );
  pushBytes(imgBytes);
  pushStr('\nendstream\nendobj\n');

  // 5: Content stream
  const contentStream = `q\n${drawW.toFixed(2)} 0 0 ${drawH.toFixed(2)} ${margin} ${drawY.toFixed(2)} cm\n/Im0 Do\nQ\n`;
  offsets.push(byteLen);
  pushStr(`5 0 obj\n<< /Length ${contentStream.length} >>\nstream\n${contentStream}endstream\nendobj\n`);

  // xref
  const xrefOffset = byteLen;
  pushStr(`xref\n0 ${offsets.length}\n`);
  pushStr('0000000000 65535 f \n');
  for (let i = 1; i < offsets.length; i += 1) {
    pushStr(`${String(offsets[i]).padStart(10, '0')} 00000 n \n`);
  }
  pushStr(`trailer\n<< /Size ${offsets.length} /Root 1 0 R >>\nstartxref\n${xrefOffset}\n%%EOF`);

  return new Blob(chunks, { type: 'application/pdf' });
};

export const TicketCard = ({ registration, event }) => {
  const [downloadingPng, setDownloadingPng] = useState(false);
  const [downloadingPdf, setDownloadingPdf] = useState(false);
  const [downloadError, setDownloadError] = useState('');

  const categoryLabel =
    registration.participant_category === 'external'
      ? 'External Participant'
      : 'Amity Student';

  const handleDownloadPng = async () => {
    setDownloadingPng(true);
    setDownloadError('');
    try {
      const canvas = await renderTicketCanvas({ registration, event });
      const dataUrl = canvas.toDataURL('image/png');
      const link = document.createElement('a');
      link.href = dataUrl;
      link.download = `${registration.uid}-TEDx-Ticket.png`;
      document.body.appendChild(link);
      link.click();
      document.body.removeChild(link);
    } catch (err) {
      console.error('PNG download failed:', err);
      setDownloadError('Could not generate PNG ticket. Please try again.');
    } finally {
      setDownloadingPng(false);
    }
  };

  const handleDownloadPdf = async () => {
    setDownloadingPdf(true);
    setDownloadError('');
    try {
      const canvas = await renderTicketCanvas({ registration, event });
      const jpegDataUrl = canvas.toDataURL('image/jpeg', 0.95);
      const pdfBlob = buildPdfFromJpegDataUrl(jpegDataUrl, canvas.width, canvas.height);
      const pdfUrl = URL.createObjectURL(pdfBlob);
      const link = document.createElement('a');
      link.href = pdfUrl;
      link.download = `${registration.uid}-TEDx-Ticket.pdf`;
      document.body.appendChild(link);
      link.click();
      document.body.removeChild(link);
      URL.revokeObjectURL(pdfUrl);
    } catch (err) {
      console.error('PDF download failed:', err);
      setDownloadError('Could not generate PDF ticket. Please try again.');
    } finally {
      setDownloadingPdf(false);
    }
  };

  return (
    <div className="space-y-6">
      {/* Two-tone TEDx Event Ticket */}
      <div className="relative overflow-hidden rounded-2xl border border-white/15 shadow-2xl grid grid-cols-1 md:grid-cols-12">
        {/* Left: Red Event Information Section */}
        <div className="md:col-span-8 bg-brand-red text-white p-6 sm:p-8 flex flex-col justify-between relative border-l-8 border-black">
          <div>
            <div className="flex items-center justify-between gap-2 mb-4">
              <span className="inline-flex items-center gap-1.5 text-xs font-sans font-bold uppercase tracking-[0.2em] text-white/90 bg-black/25 px-3 py-1 rounded-full">
                <Ticket className="w-3.5 h-3.5" />
                Official Event Pass
              </span>
              <span className="text-xs font-sans font-semibold uppercase tracking-wider bg-white/15 px-3 py-1 rounded-full">
                {categoryLabel}
              </span>
            </div>

            <h3 className="font-display text-3xl sm:text-4xl font-bold tracking-tight leading-tight">
              {event?.title || 'TEDx Event'}
            </h3>
            {event?.theme && (
              <p className="text-white/90 font-sans text-base sm:text-lg font-medium mt-1">
                {event.theme}
              </p>
            )}
          </div>

          <div className="my-6 border-t border-white/25" />

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4 text-sm font-sans">
            <div>
              <p className="text-white/75 uppercase tracking-wider text-[11px] font-semibold">
                Participant
              </p>
              <p className="text-white font-bold text-base mt-0.5 truncate">
                {registration.name}
              </p>
            </div>
            <div>
              <p className="text-white/75 uppercase tracking-wider text-[11px] font-semibold">
                Registration UID
              </p>
              <p className="text-white font-mono font-bold text-base mt-0.5 tracking-wide">
                {registration.uid}
              </p>
            </div>
            <div className="flex items-start gap-2">
              <Calendar className="w-4 h-4 text-white/85 mt-0.5 shrink-0" />
              <div>
                <p className="text-white/75 uppercase tracking-wider text-[11px] font-semibold">
                  Date
                </p>
                <p className="text-white font-semibold mt-0.5">
                  {event?.event_date || 'Date TBA'}
                </p>
              </div>
            </div>
            <div className="flex items-start gap-2">
              <MapPin className="w-4 h-4 text-white/85 mt-0.5 shrink-0" />
              <div>
                <p className="text-white/75 uppercase tracking-wider text-[11px] font-semibold">
                  Venue
                </p>
                <p className="text-white font-semibold mt-0.5">
                  {event?.venue || 'Venue TBA'}
                </p>
              </div>
            </div>
          </div>
        </div>

        {/* Right: White QR Section */}
        <div className="md:col-span-4 bg-white text-black p-6 sm:p-8 flex flex-col items-center justify-center border-t-2 md:border-t-0 md:border-l-2 border-dashed border-black/20">
          {registration.qr_ticket_url ? (
            <img
              src={registration.qr_ticket_url}
              alt={`QR Ticket for ${registration.uid}`}
              className="w-44 h-44 sm:w-48 sm:h-48 object-contain rounded-lg border border-black/10 p-1 bg-white"
            />
          ) : (
            <div className="w-44 h-44 flex items-center justify-center bg-neutral-100 rounded-lg text-xs text-neutral-500">
              QR Unavailable
            </div>
          )}

          <p className="mt-4 font-mono font-bold text-sm tracking-wider text-neutral-900">
            {registration.uid}
          </p>
          <p className="mt-1 inline-flex items-center gap-1 text-[11px] font-sans font-semibold uppercase tracking-widest text-neutral-500">
            <ShieldCheck className="w-3.5 h-3.5 text-brand-red" />
            Scan at Entry Gate
          </p>
        </div>
      </div>

      {downloadError && (
        <p className="text-sm text-red-400 text-center font-sans">{downloadError}</p>
      )}

      {/* Download Actions */}
      <div className="flex flex-col sm:flex-row gap-3">
        <Button
          type="button"
          onClick={handleDownloadPng}
          disabled={downloadingPng || !registration.qr_ticket_url}
          className="flex-1 bg-brand-red hover:bg-brand-ember text-white font-bold py-6 text-base"
        >
          <Download className="w-5 h-5 mr-2" />
          {downloadingPng ? 'Preparing PNG...' : 'Download QR Ticket (PNG)'}
        </Button>

        <Button
          type="button"
          onClick={handleDownloadPdf}
          disabled={downloadingPdf || !registration.qr_ticket_url}
          variant="outline"
          className="flex-1 border-white/20 bg-white/5 hover:bg-white/10 text-white font-semibold py-6 text-base"
        >
          <FileText className="w-5 h-5 mr-2" />
          {downloadingPdf ? 'Preparing PDF...' : 'Download Ticket (PDF)'}
        </Button>
      </div>
    </div>
  );
};
