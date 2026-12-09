import axios from 'axios';
import { useFormik } from 'formik';
import type { ReactNode } from 'react';
import * as Yup from 'yup';
import type { Engagement, EngagementInput, Organization } from '../../api/audits';
import { Button } from '../primitives/button';
import { USER_ROLE_LABELS } from '../../types';
import { cn } from '@/lib/utils';

const inputClass =
  'block h-10 w-full rounded-md border border-input bg-card px-3 text-sm text-foreground placeholder:text-muted-foreground aria-invalid:border-destructive';

interface FormValues {
  name: string;
  departmentId: string;
  process: string;
  periodStart: string;
  periodEnd: string;
  objectives: string;
  auditorIds: string[];
  policyVersions: string;
}

const schema = Yup.object({
  name: Yup.string().trim().max(200, 'Use 200 characters or fewer.').required('Name the engagement.'),
  departmentId: Yup.string().required('Choose a department.'),
  process: Yup.string().trim().max(120, 'Use 120 characters or fewer.').required('Name the process under audit.'),
  periodStart: Yup.string().required('Choose a start date.'),
  periodEnd: Yup.string()
    .required('Choose an end date.')
    .test('after-start', 'The period must end on or after its start date.', function (end) {
      const { periodStart } = this.parent as FormValues;
      return !periodStart || !end || end >= periodStart;
    }),
  objectives: Yup.string().max(4000, 'Use 4,000 characters or fewer.'),
  auditorIds: Yup.array(Yup.string().required()).max(20, 'Assign 20 auditors or fewer.'),
  policyVersions: Yup.string().test('max-lines', 'List 20 policy versions or fewer.', value => splitLines(value).length <= 20),
});

const splitLines = (value = '') => value.split('\n').map(line => line.trim()).filter(Boolean);

function initialValues(engagement?: Engagement): FormValues {
  return {
    name: engagement?.name ?? '',
    departmentId: engagement?.department.id ?? '',
    process: engagement?.process ?? 'Procure-to-Pay',
    periodStart: engagement?.periodStart ?? '',
    periodEnd: engagement?.periodEnd ?? '',
    objectives: engagement?.objectives ?? '',
    auditorIds: engagement?.auditors.map(person => person.id) ?? [],
    policyVersions: engagement?.policyVersions.join('\n') ?? '',
  };
}

function Field({ id, label, hint, error, children, className }: {
  id: string; label: string; hint?: string; error?: string; children: ReactNode; className?: string;
}) {
  return (
    <div className={cn('flex flex-col gap-1.5', className)}>
      <label htmlFor={id} className="text-sm font-medium text-foreground">{label}</label>
      {children}
      {error ? (
        <p id={`${id}-error`} className="text-sm text-destructive">{error}</p>
      ) : hint ? (
        <p id={`${id}-hint`} className="text-xs leading-relaxed text-muted-foreground">{hint}</p>
      ) : null}
    </div>
  );
}

interface EngagementFormProps {
  organization: Organization;
  engagement?: Engagement;
  submitLabel: string;
  onSubmit: (values: EngagementInput) => Promise<unknown>;
  onCancel: () => void;
}

export function EngagementForm({ organization, engagement, submitLabel, onSubmit, onCancel }: EngagementFormProps) {
  const form = useFormik<FormValues>({
    initialValues: initialValues(engagement),
    validationSchema: schema,
    onSubmit: async (values, helpers) => {
      try {
        await onSubmit({
          name: values.name.trim(),
          departmentId: values.departmentId,
          process: values.process.trim(),
          periodStart: values.periodStart,
          periodEnd: values.periodEnd,
          objectives: values.objectives.trim(),
          auditorIds: values.auditorIds,
          policyVersions: splitLines(values.policyVersions),
        });
      } catch (error) {
        if (axios.isAxiosError<{ errors?: { field: string; message: string }[] }>(error)) {
          const fieldErrors = Object.fromEntries((error.response?.data?.errors ?? []).map(item => [item.field, item.message]));
          helpers.setErrors(fieldErrors);
        }
      }
    },
  });

  const errorFor = (name: keyof FormValues) => {
    const error = form.errors[name];
    return form.touched[name] || form.submitCount > 0 ? (typeof error === 'string' ? error : undefined) : undefined;
  };
  const describe = (name: keyof FormValues, hasHint = false) => {
    if (errorFor(name)) return { 'aria-invalid': true, 'aria-describedby': `${name}-error` } as const;
    return hasHint ? { 'aria-describedby': `${name}-hint` } : {};
  };

  return (
    <form noValidate onSubmit={form.handleSubmit} className="flex flex-col gap-6 rounded-lg border border-border bg-card p-5 sm:p-6">
      <div className="grid gap-5 md:grid-cols-2">
        <Field id="name" label="Engagement name" error={errorFor('name')} className="md:col-span-2">
          <input id="name" className={inputClass} placeholder="FY26 vendor payments review" {...form.getFieldProps('name')} {...describe('name')} />
        </Field>

        <Field id="departmentId" label="Department" error={errorFor('departmentId')}>
          <select id="departmentId" className={inputClass} {...form.getFieldProps('departmentId')} {...describe('departmentId')}>
            <option value="">Choose a department</option>
            {organization.departments.map(department => (
              <option key={department.id} value={department.id}>{department.name}</option>
            ))}
          </select>
        </Field>

        <Field id="process" label="Process" error={errorFor('process')}>
          <input id="process" className={inputClass} {...form.getFieldProps('process')} {...describe('process')} />
        </Field>

        <Field id="periodStart" label="Period start" error={errorFor('periodStart')}>
          <input id="periodStart" type="date" className={inputClass} {...form.getFieldProps('periodStart')} {...describe('periodStart')} />
        </Field>

        <Field id="periodEnd" label="Period end" error={errorFor('periodEnd')}>
          <input id="periodEnd" type="date" className={inputClass} {...form.getFieldProps('periodEnd')} {...describe('periodEnd')} />
        </Field>

        <Field id="objectives" label="Objectives" hint="What this engagement must conclude on." error={errorFor('objectives')} className="md:col-span-2">
          <textarea
            id="objectives"
            rows={4}
            className={cn(inputClass, 'h-auto py-2 leading-relaxed')}
            placeholder="Confirm that vendor payments follow the approval matrix and that no invoice is paid twice."
            {...form.getFieldProps('objectives')}
            {...describe('objectives', true)}
          />
        </Field>

        <Field
          id="policyVersions"
          label="Applicable policy versions"
          hint="One per line, for example P2P Policy v3.2."
          error={errorFor('policyVersions')}
          className="md:col-span-2"
        >
          <textarea
            id="policyVersions"
            rows={3}
            className={cn(inputClass, 'h-auto py-2 font-mono leading-relaxed')}
            {...form.getFieldProps('policyVersions')}
            {...describe('policyVersions', true)}
          />
        </Field>
      </div>

      <fieldset className="flex flex-col gap-3" aria-describedby={errorFor('auditorIds') ? 'auditorIds-error' : undefined}>
        <legend className="mb-1 text-sm font-medium text-foreground">Auditors</legend>
        {organization.auditors.length ? (
          <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
            {organization.auditors.map(person => {
              const checked = form.values.auditorIds.includes(person.id);
              return (
                <label
                  key={person.id}
                  className={cn(
                    'flex min-h-14 cursor-pointer items-center gap-3 rounded-md border px-3 py-2 transition-colors',
                    checked ? 'border-primary bg-secondary' : 'border-border hover:bg-muted',
                  )}
                >
                  <input
                    type="checkbox"
                    className="size-4 accent-primary"
                    checked={checked}
                    onChange={() => form.setFieldValue(
                      'auditorIds',
                      checked ? form.values.auditorIds.filter(id => id !== person.id) : [...form.values.auditorIds, person.id],
                    )}
                  />
                  <span className="min-w-0">
                    <span className="block truncate text-sm font-medium">{person.firstName} {person.lastName}</span>
                    <span className="block truncate text-xs text-muted-foreground">{person.role ? `${USER_ROLE_LABELS[person.role]} · ` : ''}{person.email}</span>
                  </span>
                </label>
              );
            })}
          </div>
        ) : (
          <p className="text-sm text-muted-foreground">No one in your organization can be assigned yet.</p>
        )}
        {errorFor('auditorIds') && <p id="auditorIds-error" className="text-sm text-destructive">{errorFor('auditorIds')}</p>}
      </fieldset>

      <div className="flex flex-wrap justify-end gap-2 border-t border-border pt-5">
        <Button type="button" variant="ghost" onClick={onCancel}>Cancel</Button>
        <Button type="submit" disabled={form.isSubmitting}>{form.isSubmitting ? 'Saving…' : submitLabel}</Button>
      </div>
    </form>
  );
}
