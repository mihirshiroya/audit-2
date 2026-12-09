import { useMutation, useQueryClient } from '@tanstack/react-query';
import { FileText, Upload, X } from 'lucide-react';
import { useState } from 'react';
import { useDropzone, type FileRejection } from 'react-dropzone';
import { toast } from 'react-toastify';
import { apiErrorMessage } from '../../api/errors';
import { policiesApi, type Policy } from '../../api/policies';
import { queryKeys } from '../../api/queryKeys';
import { formatBytes } from '../../lib/format';
import { Button } from '../primitives/button';

const MAX_POLICY_BYTES = 5 * 1024 * 1024;
const fieldClass = 'h-10 w-full rounded-md border border-input bg-background px-3 text-sm text-foreground placeholder:text-muted-foreground';
const labelClass = 'flex flex-col gap-1.5 text-xs font-medium text-muted-foreground';

interface PolicyUploadPanelProps {
  policies: Policy[];
  onUploaded: (policy: Policy) => void;
}

export function PolicyUploadPanel({ policies, onUploaded }: PolicyUploadPanelProps) {
  const queryClient = useQueryClient();
  const [file, setFile] = useState<File | null>(null);
  const [rejected, setRejected] = useState('');
  const [policyId, setPolicyId] = useState('');
  const [title, setTitle] = useState('');
  const [label, setLabel] = useState('');
  const [effectiveFrom, setEffectiveFrom] = useState('');
  const [effectiveTo, setEffectiveTo] = useState('');

  const onDrop = (accepted: File[], refused: FileRejection[]) => {
    setRejected(refused[0] ? `${refused[0].file.name}: ${refused[0].errors[0]?.message ?? 'Not accepted'}` : '');
    if (accepted[0]) setFile(accepted[0]);
  };

  const { getRootProps, getInputProps, isDragActive, open } = useDropzone({
    onDrop,
    accept: {
      'text/plain': ['.txt'],
      'application/pdf': ['.pdf'],
      'application/vnd.openxmlformats-officedocument.wordprocessingml.document': ['.docx'],
    },
    maxFiles: 1,
    maxSize: MAX_POLICY_BYTES,
    noClick: true,
    noKeyboard: true,
  });

  const upload = useMutation({
    mutationFn: () => policiesApi.upload({
      file: file!,
      policyId: policyId || undefined,
      title: title.trim(),
      label: label.trim(),
      effectiveFrom,
      effectiveTo: effectiveTo || undefined,
    }),
    onSuccess: async policy => {
      setFile(null);
      setTitle('');
      setLabel('');
      setEffectiveTo('');
      toast.success(`${policy.title} v${policy.versions[0]?.label ?? ''} uploaded`);
      await queryClient.invalidateQueries({ queryKey: queryKeys.policies.all });
      await queryClient.invalidateQueries({ queryKey: queryKeys.findings.all, refetchType: 'none' });
      onUploaded(policy);
    },
  });

  const datesValid = Boolean(effectiveFrom) && (!effectiveTo || effectiveTo >= effectiveFrom);
  const canSubmit = Boolean(file) && (policyId || title.trim()) && datesValid && !upload.isPending;
  const error = rejected || (upload.isError ? apiErrorMessage(upload.error, 'The policy could not be uploaded.') : '');

  return (
    <form
      aria-labelledby="policy-upload-title"
      className="flex flex-col gap-4 rounded-lg border border-border bg-card p-5"
      onSubmit={event => {
        event.preventDefault();
        if (canSubmit) upload.mutate();
      }}
    >
      <div>
        <h2 id="policy-upload-title" className="text-base font-semibold">Upload a policy</h2>
        <p className="mt-1 text-xs leading-relaxed text-muted-foreground text-pretty">
          TXT, PDF or DOCX up to 5 MB. Numbered clauses such as 3.1 are kept as they are; anything else is split into
          short passages.
        </p>
      </div>

      <label className={labelClass}>
        <span>Policy</span>
        <select value={policyId} onChange={event => setPolicyId(event.target.value)} className={fieldClass}>
          <option value="">A new policy</option>
          {policies.map(policy => <option key={policy.id} value={policy.id}>{policy.title} (new version)</option>)}
        </select>
      </label>
      {!policyId && (
        <label className={labelClass}>
          <span>Policy title</span>
          <input value={title} maxLength={200} onChange={event => setTitle(event.target.value)} placeholder="Travel and Expenses Policy" className={fieldClass} />
        </label>
      )}
      <div className="grid gap-3 sm:grid-cols-3 lg:grid-cols-1 xl:grid-cols-3">
        <label className={labelClass}>
          <span>Version label</span>
          <input value={label} maxLength={40} onChange={event => setLabel(event.target.value)} placeholder="2.0" className={fieldClass} />
        </label>
        <label className={labelClass}>
          <span>Effective from</span>
          <input type="date" required value={effectiveFrom} onChange={event => setEffectiveFrom(event.target.value)} className={fieldClass} />
        </label>
        <label className={labelClass}>
          <span>Effective to (optional)</span>
          <input type="date" value={effectiveTo} min={effectiveFrom || undefined} onChange={event => setEffectiveTo(event.target.value)} className={fieldClass} />
        </label>
      </div>

      <div
        {...getRootProps()}
        className={`flex flex-col items-center gap-2 rounded-lg border border-dashed px-4 py-6 text-center transition-colors ${
          isDragActive ? 'border-primary bg-primary/5' : 'border-input bg-background'
        }`}
      >
        <input {...getInputProps()} aria-label="Policy file" />
        <Upload className="size-5 text-muted-foreground" aria-hidden="true" />
        <p className="text-sm font-medium">{isDragActive ? 'Drop the policy here' : 'Drag a policy file here'}</p>
        <Button type="button" variant="outline" size="sm" onClick={open}>Choose file</Button>
      </div>

      {file && (
        <div className="flex items-center justify-between gap-3 rounded-md border border-border px-3 py-2 text-sm">
          <span className="flex min-w-0 items-center gap-2">
            <FileText className="size-4 shrink-0 text-primary" aria-hidden="true" />
            <span className="truncate font-mono text-xs">{file.name}</span>
          </span>
          <span className="flex items-center gap-2">
            <span className="text-xs tabular-nums text-muted-foreground">{formatBytes(file.size)}</span>
            <button type="button" aria-label={`Remove ${file.name}`} onClick={() => setFile(null)} className="rounded p-1 text-muted-foreground hover:bg-muted hover:text-foreground">
              <X className="size-4" aria-hidden="true" />
            </button>
          </span>
        </div>
      )}

      {error && (
        <p role="alert" className="rounded-md border border-risk-high/25 bg-risk-high/5 px-3 py-2 text-sm text-risk-high">{error}</p>
      )}

      <Button type="submit" disabled={!canSubmit}>{upload.isPending ? 'Uploading…' : 'Upload policy'}</Button>
    </form>
  );
}
