# kaizen-language-pack {"kind":"language_pack","language":"english","schema_version":1,"role":"messages"}
"""English argument tokens and their help for the Reprose campaign CLI."""

PACK = {
    'campaign.flag.all': '--all',
    'campaign.flag.apply': '--apply',
    'campaign.flag.campaign': '--campaign',
    'campaign.flag.completion-sha256': '--completion-sha256',
    'campaign.flag.limit': '--limit',
    'campaign.flag.patches': '--patches',
    'campaign.flag.rel': '--rel',
    'campaign.flag.review': '--review',
    'campaign.flag.target': '--target',
    'campaign.flag.words': '--words',
    'campaign.help.flag.all': 'deploy every ready file instead of the next one',
    'campaign.help.flag.apply': 'return the file to ready; never launch a runner',
    'campaign.help.flag.campaign': 'campaign.json path',
    'campaign.help.flag.completion-sha256': "exact digest of the file's current completion record, which "
                                            'inspection shows',
    'campaign.help.flag.limit': 'maximum number of manifest entries',
    'campaign.help.flag.patches': 'worker patch submission path',
    'campaign.help.flag.rel': 'exact manifest-relative source path',
    'campaign.help.flag.review': 'parent review file path',
    'campaign.help.flag.target': 'root folder the reviewed candidate deploys into',
    'campaign.help.flag.words': "the owner's approval, in the owner's own words",
}
