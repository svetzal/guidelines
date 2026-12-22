defmodule Shop.Orders do
  @moduledoc false

  @states ~w(open paid)
  @state_atoms Map.new(@states, &{&1, String.to_atom(&1)})
  @greeting "Hello <%= name %>"

  def state(name), do: Map.fetch(@state_atoms, name)

  def greet(name), do: EEx.eval_string(@greeting, name: name)

  def receipt do
    path = Path.join(:code.priv_dir(:shop), "receipt.eex")
    EEx.eval_file(path, [])
  end

  def columns, do: Enum.map(["name", "price"], &String.to_atom/1)

  # Nothing in this module shows who names the metric, or who wrote the rule.
  def metric(name), do: :"orders_#{name}"

  def apply_rule(rule, order) do
    {total, _binding} = Code.eval_string(rule, order: order)
    total
  end

  def decode(body), do: Jason.decode(body, keys: :atoms!)

  # The field `metric` of an answer is not a call of `metric/1` above.
  def last_metric(url), do: Req.get!(url).metric

  def copy(names), do: Enum.slice(names, ..)

  def paid(orders), do: where(orders, [order, ..., customer], customer.paid)
end
