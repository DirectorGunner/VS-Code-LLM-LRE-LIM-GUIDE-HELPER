GUIDANCE: protected tokens

Every identifier, number, flag, path, quoted literal, link and API name of the source part stays
in the replacement, in the same count and the same relative order, character for character. Add
no token the part does not hold, and never copy a token from the immutable parts around it, since
the engine supplies those.

  source:   Set MaxConnections to 64 in DefaultEngine.ini and restart the server.
  refused:  Set the connection cap in the engine configuration and restart.
  accepted: In DefaultEngine.ini, give MaxConnections the value 64, then restart the server.
