"""Explicit formatted consumers under the campaign.* message keys."""

SHARED_CAMPAIGN_FORMAT_KEYS = frozenset({
    'campaign.helper.lock.access',
    'campaign.helper.lock.acquire',
    'campaign.helper.lock.directory',
    'campaign.helper.lock.reentered',
    'campaign.helper.lock.registry',
    'campaign.helper.lock.release',
    'campaign.helper.lock.timeout',
    'campaign.helper.lock.timing',
    'campaign.helper.marker.exclude',
    'campaign.helper.marker.keys',
    'campaign.helper.marker.kind',
    'campaign.helper.marker.load',
    'campaign.helper.marker.object',
    'campaign.helper.marker.schema',
    'campaign.helper.marker.skill',
    'campaign.helper.root.refused',
    'campaign.helper.root.undeclared',
})
