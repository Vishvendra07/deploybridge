# Logistics

- Inputs. The local HTTP shipment fixture and signed webhook deliveries with one replay ID each.
- Mapping. Use tracking number as the identity and normalize the route, service tier, and shipment status. Delays generate local exception outbox work.
- Acceptance. Expect three ready records and one rejected status in the unmodified fixture. Run apply and reconcile, repeat apply with zero writes, then roll back three changes and verify cancellation of the pending exception.
- Handover. Inspect the support counts before promoting a mapping. When recovering a partial run, retry the same approved execution. If a delivery ID reappears with different content, investigate the source instead of replaying it.
