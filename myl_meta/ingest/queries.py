"""Queries GraphQL, copiadas del bundle publico de torneos.myl.cl."""

TOURNAMENT_LIST = """
query TournamentListV2($TournamentListInputV2: TournamentListInputV2!) {
  TournamentListV2(input: $TournamentListInputV2) {
    status { success name detail }
    total
    pages
    Tournaments {
      id name startDate maxPlayers rounds isPresential isPrivate statusId
      Store { name }
      Format { name }
      TournamentType { name }
      TournamentStatus { name }
      Game { id name }
    }
  }
}
"""

ROUNDS = """
query allTournamentRounds($tournamentId: Int!, $paginate: Int) {
  allTournamentRounds(
    filter: { tournamentId: $tournamentId }
    orderBy: sortOrder_ASC
    paginate: $paginate
  ) {
    id name sortOrder statusId totalMatches tournamentId
  }
}
"""

ROUND_DETAIL = """
query TournamentRound($id: Int!) {
  TournamentRound(id: $id) {
    id name sortOrder statusId
    TournamentMatches(paginate: 99999) {
      id tournamentId roundId table reported draw
      dropPlayer dropOpponent winnerVictories loserVictories
      playerId opponentId winnerId loserId
      Player { id drop raceId points Person { id fullName urlAvatar code } }
      Opponent { id drop raceId points Person { id fullName urlAvatar code } }
    }
  }
}
"""

STANDING = """
query TournamentStanding($TournamentStandingInput: TournamentStandingInput!) {
  TournamentStanding(input: $TournamentStandingInput) {
    status { success name detail }
    Standing {
      id playerId position points omw pgw ogw
      TournamentPlayer {
        id drop raceId
        Person { id fullName urlAvatar code }
      }
    }
  }
}
"""
