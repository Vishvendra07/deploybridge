# Healthcare administration

- Inputs. Synthetic FHIR R4 Patients, Appointments, and DocumentReferences.
- Mapping. Use Appointment ID as the import identity, Patient alias as the display name, DocumentReference description as metadata, and appointment status for the canonical stage. Keep the raw fixture isolated in the sandbox.
- Acceptance. Discover two appointments. Verify both approved records after apply. Repeat apply with zero writes, then roll back both records. The HAPI profile uses the same synthetic resource set through FHIR endpoints.
- Handover. The operator owns discovery, plan approval, and investigation of invalid status or missing patient data. Export the result with the support endpoint. No outbound notifications are configured for this deployment.
