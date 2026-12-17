using System.Windows;
using System.Windows.Controls;
using System.Windows.Controls.Primitives;
using TravelCoreClient.Services;

namespace TravelCoreClient
{
    public partial class NavigationMenu : UserControl
    {
        public NavigationMenu()
        {
            InitializeComponent();
            ApplyRole();
        }

        public void ApplyRole()
        {
            UserNameText.Text = Session.Username ?? "Пользователь";
            UserRoleText.Text = Session.RoleDisplayName;
            CountriesButton.Visibility = Session.IsInRole("admin")
                ? Visibility.Visible : Visibility.Collapsed;
            HotelsButton.Visibility = Session.IsInRole("admin", "manager")
                ? Visibility.Visible : Visibility.Collapsed;
            PaymentsButton.Visibility = Session.IsInRole("admin", "manager")
                ? Visibility.Visible : Visibility.Collapsed;
            ReportsButton.Visibility = Session.IsInRole("admin", "manager")
                ? Visibility.Visible : Visibility.Collapsed;
            UsersButton.Visibility = Session.IsInRole("admin")
                ? Visibility.Visible : Visibility.Collapsed;
        }

        private void OpenMainPage(object sender, RoutedEventArgs e) =>
            Navigate(DashboardButton, new MainPage());

        private void OpenClientsPage(object sender, RoutedEventArgs e) =>
            Navigate(ClientsButton, new ClientsPage());

        private void OpenCountriesPage(object sender, RoutedEventArgs e) =>
            Navigate(CountriesButton, new CountriesPage());

        private void OpenHotelsPage(object sender, RoutedEventArgs e) =>
            Navigate(HotelsButton, new HotelsPage());

        private void OpenToursPage(object sender, RoutedEventArgs e) =>
            Navigate(ToursButton, new ToursPage());

        private void OpenBookingsPage(object sender, RoutedEventArgs e) =>
            Navigate(BookingsButton, new BookingsPage());

        private void OpenPaymentsPage(object sender, RoutedEventArgs e) =>
            Navigate(PaymentsButton, new PaymentsPage());

        private void OpenReportsPage(object sender, RoutedEventArgs e) =>
            Navigate(ReportsButton, new ReportsPage());

        private void OpenUsersPage(object sender, RoutedEventArgs e) =>
            Navigate(UsersButton, new UsersPage());

        private void Navigate(ToggleButton activeButton, Page page)
        {
            if (Application.Current.MainWindow is not MainWindow mainWindow) return;

            foreach (var button in new[]
                     {
                         DashboardButton, ToursButton, ClientsButton, BookingsButton,
                         PaymentsButton, CountriesButton, HotelsButton, ReportsButton, UsersButton
                     })
            {
                button.IsChecked = button == activeButton;
            }

            mainWindow.MainFrame.Navigate(page);
        }

        private void Logout_Click(object sender, RoutedEventArgs e) => AuthService.Logout();
    }
}
