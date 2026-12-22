defmodule Adherence.Casts do
  @moduledoc "Does a changeset take a field that the system owns from a request?"

  @behaviour Adherence.Runner

  alias Adherence.{FieldList, Names, Node, Origins, Place, SourceModule, Verdict, Workspace}
  alias Adherence.Origin.Outside

  @cast Names.wanted(~w(Ecto.Changeset.cast))

  # Whose a record is, and who made it.
  @ownership ~w(
    account_id author_id company_id created_by created_by_id creator_id inserted_by
    inserted_by_id org_id organisation_id organization_id owner_id team_id tenant_id
    updated_by updated_by_id user_id workspace_id
  )

  # What the system itself records.
  @records ~w(confirmed_at hashed_password inserted_at password_hash updated_at)

  # What an account may do. The person who runs a shop can have a page that sets one of
  # these, and then a changeset of its own for it. It is a fault to take one along with
  # the fields that everybody fills in.
  @privileges ~w(admin is_admin is_superuser superuser)

  # These say who may do what in one project, and who wrote a message in another. They
  # are listed, and never a fault here.
  @roles ~w(permissions role roles)

  @system_owned @ownership ++ @records ++ @privileges ++ @roles

  @impl true
  def check(workspace, _config) do
    casts =
      for module <- Workspace.running_modules(workspace),
          {%Node{children: arguments} = node, _around} = place <- module.code,
          length(arguments) in [3, 4],
          node.kind == :call and SourceModule.find_name(module, node, @cast) != nil,
          do: {module, place}

    given = if casts == [], do: %{}, else: Origins.arguments(workspace)

    sorted =
      casts
      |> Enum.map(fn {module, place} -> sort(module, place, given) end)
      |> Enum.group_by(&elem(&1, 0), &elem(&1, 1))

    judge(%{
      casts: length(casts),
      system_fields_cast_from_requests: sorted[:from_request] || [],
      system_fields_cast_from_values_of_unknown_origin: sorted[:unknown_origin] || [],
      casts_with_unread_field_lists: sorted[:unread_list] || []
    })
  end

  defp judge(%{casts: 0} = signals),
    do: Verdict.not_applicable(signals, ["no changeset casts anything"])

  defp judge(%{system_fields_cast_from_requests: [_ | _] = found} = signals) do
    fields = found |> Enum.flat_map(& &1.fields) |> Enum.uniq() |> Enum.sort() |> Enum.join(", ")

    evidence = "#{length(found)} changeset(s) let a request set what the system owns: #{fields}"
    Verdict.refuted(signals, [evidence], found)
  end

  defp judge(signals) do
    Verdict.no_fault(
      signals,
      "none of the #{signals.casts} cast(s) visibly takes a field that the system owns from a " <>
        "request",
      "A check cannot tell which other fields of this project are the system's own.",
      [
        {signals.system_fields_cast_from_values_of_unknown_origin,
         "cast(s) permit a field that the system owns",
         "Whether a request can reach it is for a reader to judge."},
        {signals.casts_with_unread_field_lists,
         "cast(s) permit fields that the check cannot read",
         "Whether the system owns one of them is for a reader to judge."}
      ]
    )
  end

  # `{sort, finding}` for a cast:
  #
  #   * `:from_request`: the values visibly come from outside, with that field in them
  #   * `:unknown_origin`: no value from outside visibly reaches that field
  #   * `:unread_list`: the permitted fields are not written where a reader can see them
  #   * `:no_owned_field`: it permits none that the system owns
  defp sort(module, {node, _around} = place, given) do
    finding = %{where: SourceModule.where(module, node)}

    case permitted_fields(module, place) do
      nil -> {:unread_list, finding}
      permitted -> by_origin(finding, permitted, given |> Map.get(node.id, []) |> Enum.at(1))
    end
  end

  defp by_origin(finding, permitted, values) do
    owned = permitted |> Enum.filter(&(&1 in @system_owned)) |> Enum.sort()

    case Enum.filter(owned, &(from_request?(values, &1) and fault?(&1, permitted))) do
      [] when owned == [] -> {:no_owned_field, finding}
      [] -> {:unknown_origin, Map.put(finding, :fields, owned)}
      fields -> {:from_request, Map.merge(finding, %{fields: fields, from: values.source})}
    end
  end

  defp from_request?(%Outside{} = values, field), do: Outside.can_set?(values, field)
  defp from_request?(_other_origin, _field), do: false

  # Is it wrong for a request to set this, beside the other permitted fields?
  defp fault?(field, permitted) when field in @privileges,
    do: Enum.any?(permitted, &(&1 not in @system_owned))

  defp fault?(field, _permitted), do: field not in @roles

  # The names in the third argument: a list, an attribute, or a variable set to one.
  defp permitted_fields(module, {%Node{children: [_data, _values, permitted | _]}, _} = place),
    do: permitted |> written_list(place) |> then(&FieldList.names(module, &1))

  defp written_list(%Node{kind: :var, value: name}, place) do
    with %Node{} = definition <- Place.enclosing(place, SourceModule.definitions()),
         [value] <- values_of(name, definition) do
      value
    else
      _none_or_more -> nil
    end
  end

  defp written_list(%Node{} = permitted, _place), do: permitted

  defp values_of(name, definition) do
    for %Node{kind: :call, value: "=", children: [%Node{value: ^name}, value]} <-
          Node.walk(definition),
        do: value
  end
end
